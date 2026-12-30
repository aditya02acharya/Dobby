"""Running a command on clean copies of what the person gave, as a test of a repair.

The folder of the job cannot show that: programs have changed things in it. So each attempt has a
workspace of its own, laid out like the one of the job, and what the test needs is added to it.
"""

import asyncio
import re
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import MaterialUse
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxRefused, SandboxUnavailable
from dobby.sandbox.models import ExecResult
from dobby.sources.languages import language_of
from dobby.sources.material_rows import Item
from dobby.sources.projects import open_project
from dobby.sources.quotable import why_not_read
from dobby.sources.traces import Trace
from dobby.store.blobs import Blobs
from dobby.store.tables import CommandRow, JobRow

from .failures import Target, reported_in
from .workcopy import copy_path, lay_out

SECONDS = 300
_LONGEST_REPORT = 1_000_000  # characters of a text in which a trace is looked for
_REPORTS = re.compile(r"\.(?:txt|log|md|markdown|out|err|eml)$|^[^.]+$", re.IGNORECASE)


async def home_of(blobs: Blobs, item: Item) -> tuple[str, list[str]]:
    """Where its commands run, and its files as they are named there. Archives often hold one
    folder with everything in it, and that is the project then."""
    if not item.is_archive:
        return str(PurePosixPath(copy_path(item)).parent), [item.name]
    project = await asyncio.to_thread(open_project, blobs.path(item.file.sha256))
    paths = [member.path for member in project.members]
    tops = {path.split("/", 1)[0] for path in paths}
    if len(tops) != 1 or any("/" not in path for path in paths):
        return copy_path(item), paths
    top = tops.pop()
    return f"{copy_path(item)}/{top}", [path.removeprefix(f"{top}/") for path in paths]


async def attempt(
    sandbox: Sandbox,
    blobs: Blobs,
    space: str,
    items: Sequence[Item],
    folder: str,
    command: str,
    files: Sequence[Mapping[str, Any]],
    *,
    instead: Mapping[str, str] | None = None,
) -> ExecResult:
    """`files` are added to `folder`, where `command` runs. `instead` are the hashes of what
    stands in the place of an original, by its file id. The workspace is removed again."""
    try:
        await lay_out(sandbox, blobs, space, items, instead)
        for file in files:
            await sandbox.put(space, f"{folder}/{file['path']}", str(file["text"]).encode())
        # Servers on this machine are allowed, because many tests start one.
        return await sandbox.exec(
            space, ["bash", "-c", command], cwd=folder, timeout=SECONDS, loopback=True
        )
    finally:
        try:
            await sandbox.clear(space)
        except SandboxUnavailable, SandboxRefused:
            pass  # it removes unused workspaces by itself


async def reports(session: AsyncSession, job_id: str) -> list[str]:
    """What the person wrote, where a trace may be quoted."""
    job = await session.get_one(JobRow, job_id)
    later = select(CommandRow.text).where(CommandRow.job_id == job_id).order_by(CommandRow.number)
    return [job.request, *await session.scalars(later)]


async def traces_about(
    blobs: Blobs, written: Sequence[str], items: Sequence[Item], target: Target
) -> list[Trace]:
    """What the person saw, from their words and the texts they gave."""
    texts = list(written)
    for item in items:
        sha = item.file.text_sha256
        if sha and _REPORTS.search(item.name) and not why_not_read(item.row):
            text = await blobs.get_text(sha)
            if len(text) <= _LONGEST_REPORT:
                texts.append(text)
    return reported_in(texts, target)


def target_of(
    item: Item, items: Sequence[Item], paths: Sequence[str], files: Sequence[Mapping[str, Any]]
) -> Target:
    others = [
        each
        for each in items
        if each.file.id != item.file.id
        and each.use == MaterialUse.CHANGE
        and (each.is_archive or language_of(each.name))
    ]
    return Target(
        paths=paths,
        added=[str(file["path"]) for file in files],
        not_here=item.receipt.not_runnable,
        alone=not item.is_archive and not others,
    )
