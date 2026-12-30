"""Fetching a folder of a workspace as one zip, however many files are in it."""

import json
from collections.abc import Collection
from pathlib import PurePosixPath
from secrets import token_hex

from .client import Sandbox
from .errors import CouldNotProcess, SandboxFileMissing
from .noise import SCRATCH

MOST_FILES = 5_000
LARGEST_FOLDER = 256 * 1024**2  # unpacked
_LARGEST_ZIP = 256 * 1024**2
_SECONDS = 300
# Links are passed over: what they lead to may lie anywhere. The same files always give the same
# zip, so that storing a folder again without a change is no new version.
_PROGRAM = """
import json, os, sys, zipfile
folder, target, most, largest, left_out = json.loads(sys.stdin.read())
found, size = [], 0
def closed(error):
    raise error
for place, folders, names in os.walk(folder, onerror=closed if os.path.isdir(folder) else None):
    folders[:] = sorted(name for name in folders if name not in left_out)
    for name in names:
        path = os.path.join(place, name)
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        found.append((os.path.relpath(path, folder), path))
        size += os.path.getsize(path)
print(json.dumps([os.path.isdir(folder), len(found), size]))
if 0 < len(found) <= most and size <= largest:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in sorted(found):
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = (0o755 if os.stat(path).st_mode & 0o100 else 0o644) << 16
            with open(path, "rb") as source, archive.open(entry, "w") as packed:
                while piece := source.read(1 << 20):
                    packed.write(piece)
"""


async def fetch_folder(
    sandbox: Sandbox, job_id: str, folder: str, *, leaving_out: Collection[str]
) -> bytes:
    """Raises `SandboxFileMissing` when there is no such folder."""
    target = f"{SCRATCH}{token_hex(8)}.zip"
    asked = [folder or ".", target, MOST_FILES, LARGEST_FOLDER, sorted(leaving_out)]
    try:
        result = await sandbox.exec(
            job_id, ["python", "-I", "-c", _PROGRAM], stdin=json.dumps(asked), timeout=_SECONDS
        )
        try:
            exists, files, size = json.loads(result.stdout.partition("\n")[0])
        except ValueError:
            exists, files, size = True, 0, 0
        name = PurePosixPath(folder).name or "."
        if not exists:
            raise SandboxFileMissing(f"There is no folder “{name}”.")
        if files > MOST_FILES or size > LARGEST_FOLDER:
            raise CouldNotProcess(
                f"The folder “{name}” is too large to deliver: at most {MOST_FILES:,} files and "
                f"{LARGEST_FOLDER // 1024**2} MB. Leave out what the recipient does not need."
            )
        if not result.ok:
            raise CouldNotProcess(
                f"The folder “{name}” could not be read. Files in it may be closed: see chmod."
            )
        if not files:
            raise CouldNotProcess(f"The folder “{name}” has no files that could be delivered.")
        return await sandbox.get(job_id, target, max_bytes=_LARGEST_ZIP)
    finally:
        await sandbox.delete(job_id, target)
