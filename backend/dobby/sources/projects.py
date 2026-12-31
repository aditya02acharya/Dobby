"""A project that was handed over as a zip, looked through without unpacking it to disk.

Only the sandbox unpacks one, and it gets `cleaned`: without what a program makes again by itself,
such as `node_modules`.
"""

import io
import lzma
import re
import stat
import zipfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, BinaryIO

from dobby.contract import Member
from dobby.core.errors import Invalid, NotFound

from .languages import language_of

_MOST_ENTRIES = 5_000
_MOST_LISTED = 100_000  # with those that are left out
_MOST_BYTES = 1024**3
_HIGHEST_RATIO = 100
_HARMLESS_BYTES = 10 * 1024**2  # a small text of equal lines packs better than that ratio
_CHUNK = 1024**2
MOST_SEARCHED = 50 * 1024**2  # bytes of text in which secrets are looked for: some ten seconds

# Made again by a program, or kept by one for itself. The web app leaves out the same folders.
_NAMES_LEFT_OUT = """
node_modules .git .hg .svn .venv venv __pycache__ .tox .nox .mypy_cache .pytest_cache .ruff_cache
dist build target .next .nuxt .gradle .idea .terraform __MACOSX
"""
LEFT_OUT = frozenset(_NAMES_LEFT_OUT.split())
_LITTER = frozenset({".DS_Store", "Thumbs.db"})

_NAMES_OF_STARTS = """
main.py app.py cli.py manage.py __main__.py wsgi.py asgi.py index.js main.js server.js app.js
index.ts main.ts server.ts main.go main.rs Main.java Program.cs index.php index.html
"""
_STARTS = frozenset(_NAMES_OF_STARTS.split())
_TEST = re.compile(
    r"(?:^|/)(?:test_[^/]+\.py|[^/]+_(?:test|spec)\.(?:py|go|rb)|[^/]+Tests?\.(?:java|kt|cs))$"
    r"|\.(?:test|spec)\.[cm]?[jt]sx?$"
)

type Zip = Path | BinaryIO


class Locked(Invalid):
    """It opens only with a password."""


@dataclass(frozen=True)
class Project:
    members: tuple[Member, ...]  # in the order of their paths
    left_out: tuple[str, ...]  # names of folders
    languages: tuple[str, ...]  # the most used first
    entry_points: tuple[str, ...]  # paths of what somebody would start
    tests: bool


def open_project(path: Zip) -> Project:
    """Raises `Invalid` for what is not taken, with the reason in words."""
    with _open(path) as archive:
        kept, left_out = _sorted_out(archive)
    members = tuple(Member(path=name, size_bytes=kept[name].file_size) for name in sorted(kept))
    names = [member.path for member in members]
    used = Counter(filter(None, map(language_of, names)))
    starts = [name for name in names if PurePosixPath(name).name in _STARTS]
    starts.sort(key=lambda name: (name.count("/"), name))
    return Project(
        members=members,
        left_out=left_out,
        languages=tuple(language for language, _ in used.most_common()),
        entry_points=tuple(starts[:5]),
        tests=any(_TEST.search(name) for name in names),
    )


def unpacks_too_far(size: int, packed: int) -> bool:
    """Whether a zip was made to fill a memory or a disk. What people make packs far less well."""
    return size > max(_HARMLESS_BYTES, packed * _HIGHEST_RATIO)


def top_folder(paths: Iterable[str]) -> str:
    """The one folder that holds everything, or nothing. Archives often have one, and that is the
    project then: it is where a person stands when they run its commands or apply a patch."""
    tops = {path.split("/", 1)[0] if "/" in path else "" for path in paths}
    return tops.pop() if len(tops) == 1 else ""


def read_member(path: Zip, member: str, most: int = 2_000_000) -> bytes:
    """The beginning of one file, up to `most` bytes."""
    with _open(path) as archive:
        kept, _ = _sorted_out(archive)
        if member not in kept:
            raise NotFound(f"There is no {member} in this project.")
        return _read(archive, kept[member], most)


def read_members(
    path: Zip, *, most: int, wanted: Callable[[str], bool] = lambda _: True
) -> Iterator[tuple[str, bytes]]:
    """Every file of up to `most` bytes, the small ones first. A damaged one is passed over."""
    with _open(path) as archive:
        kept, _ = _sorted_out(archive)
        for name, entry in sorted(kept.items(), key=lambda item: (item[1].file_size, item[0])):
            if entry.file_size <= most and wanted(name):
                try:
                    yield name, _read(archive, entry, most)
                except Invalid:
                    continue


def cleaned(path: Path) -> bytes:
    """The zip without what was left out, and with the paths of `Project.members`. The very same
    bytes when nothing has to change."""
    with _open(path) as archive:
        kept, _ = _sorted_out(archive)
        files = [entry.orig_filename for entry in archive.infolist() if not entry.is_dir()]
        if files == list(kept):
            return path.read_bytes()
        written = io.BytesIO()
        with zipfile.ZipFile(written, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as copy:
            for name, entry in kept.items():
                info = zipfile.ZipInfo(name, entry.date_time)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = entry.external_attr
                with _entry(archive, entry) as source, copy.open(info, "w") as target:
                    while chunk := _piece(source, entry):
                        target.write(chunk)
        return written.getvalue()


def _open(path: Zip) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, ValueError, NotImplementedError, OSError) as error:
        raise Invalid("This zip is damaged and could not be opened. Pack it again.") from error


def _sorted_out(archive: zipfile.ZipFile) -> tuple[dict[str, zipfile.ZipInfo], tuple[str, ...]]:
    """What counts, by path, and the names of the folders that do not. Reads only the list of
    contents, whose sizes a file can lie about: it then turns out to be damaged when it is read."""
    entries = archive.infolist()
    if len(entries) > _MOST_LISTED:
        raise Invalid(_too_many(len(entries)))
    kept: dict[str, zipfile.ZipInfo] = {}
    left_out: dict[str, None] = {}
    for entry in entries:
        name = entry.filename.replace("\\", "/")
        parts = PurePosixPath(name).parts
        if ignored := next((part for part in parts if part in LEFT_OUT), None):
            left_out[ignored] = None
            continue
        if name.startswith("/") or ".." in parts or re.match(r"[A-Za-z]:", name):
            raise Invalid(
                f"This zip was not taken, because “{_short(name)}” in it leads out of its own "
                "folder. Pack the project again."
            )
        mode = entry.external_attr >> 16
        if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise Invalid(
                f"This zip was not taken, because “{_short(name)}” in it is a link to something "
                "else. Pack it again with the file itself, or without it."
            )
        if entry.is_dir() or name.endswith("/") or parts[-1:] == () or parts[-1] in _LITTER:
            continue
        kept["/".join(part for part in parts if part != ".")] = entry
    if len(kept) > _MOST_ENTRIES:
        raise Invalid(_too_many(len(kept)))
    if any(entry.flag_bits & 0x1 for entry in kept.values()):
        raise Locked("This zip has a password. Add a copy without one.")
    size = sum(entry.file_size for entry in kept.values())
    packed = sum(entry.compress_size for entry in kept.values())
    if size > _MOST_BYTES:
        raise Invalid(
            f"This zip unpacks to {size / 1024**3:.1f} GB, and Dobby takes projects of up to 1 GB. "
            "Leave out what is not needed."
        )
    if unpacks_too_far(size, packed):
        raise Invalid(
            "This zip was not taken, because it unpacks to far more than an ordinary one. Add the "
            "files themselves."
        )
    return kept, tuple(left_out)


def _read(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, most: int) -> bytes:
    with _entry(archive, entry) as file:
        return _piece(file, entry, most)


def _piece(file: IO[bytes], entry: zipfile.ZipInfo, most: int = _CHUNK) -> bytes:
    try:
        return file.read(most)
    except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError, OSError) as error:
        raise Invalid(f"“{_short(entry.filename)}” in this zip is damaged.") from error


def _entry(archive: zipfile.ZipFile, entry: zipfile.ZipInfo) -> IO[bytes]:
    try:
        return archive.open(entry)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError) as error:
        raise Invalid(
            f"“{_short(entry.filename)}” in this zip could not be read. Pack it again."
        ) from error


def _too_many(count: int) -> str:
    return (
        f"This zip holds {count:,} files, and Dobby takes projects of up to {_MOST_ENTRIES:,}. "
        "Leave out what is not needed."
    )


def _short(name: str) -> str:
    plain = "".join(character for character in name if character.isprintable())
    return plain if len(plain) <= 80 else f"…{plain[-79:]}"
