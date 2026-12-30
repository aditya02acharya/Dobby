"""Unpacking a zip that somebody else made, into a folder where nothing else is yet.

What the zip says about itself is only believed when it is a reason to refuse. The bytes are
counted while they are unpacked, because the sizes it declares may be lies.
"""

import stat
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .errors import CouldNotProcess, NotAllowed, TooLarge
from .settings import MB
from .tree import split

MOST_ENTRIES = 5000
_LARGEST = 1024 * MB  # unpacked
_HIGHEST_RATIO = 100
_RATIO_COUNTS_FROM = 10 * MB  # a small file of blanks is no attack
_CHUNK = MB


@dataclass(frozen=True)
class Unpacked:
    files: int
    size: int


def unpack(
    archive: Path, folder: Path, *, largest_file: int, check_room: Callable[[int], None]
) -> Unpacked:
    """Everything or an error. `folder` must be new, and nobody else may know where it is."""
    try:
        with zipfile.ZipFile(archive) as opened:
            entries = opened.infolist()
            _look_through(entries)
            check_room(sum(entry.file_size for entry in entries))  # no entry yields more than that
            packed = archive.stat().st_size
            folder.mkdir(mode=0o755)
            files = size = 0
            for entry in entries:
                target = folder.joinpath(*split(entry.filename))
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                size += _write(opened, entry, target, size, packed, largest_file)
                files += 1
    except (zipfile.BadZipFile, EOFError, NotImplementedError, RuntimeError, ValueError) as error:
        raise CouldNotProcess("This archive is damaged and cannot be unpacked.") from error
    except FileExistsError, NotADirectoryError:
        raise CouldNotProcess("Two entries of this archive have the same name.") from None
    return Unpacked(files, size)


def _look_through(entries: list[zipfile.ZipInfo]) -> None:
    """From the list at the end of the archive, before anything is unpacked."""
    if len(entries) > MOST_ENTRIES:
        raise TooLarge(f"This archive has more than {MOST_ENTRIES:,} entries.")
    for entry in entries:
        split(entry.filename)
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise NotAllowed(
                f"{entry.filename!r} is a link or a device, which an archive may not hold.",
                path=entry.filename,
            )
        if entry.flag_bits & 0x1:
            raise CouldNotProcess("This archive is protected by a password.")


def _write(
    archive: zipfile.ZipFile,
    entry: zipfile.ZipInfo,
    target: Path,
    before: int,
    packed: int,
    largest_file: int,
) -> int:
    size = 0
    with archive.open(entry) as source, target.open("xb") as stream:
        while chunk := source.read(_CHUNK):
            size += len(chunk)
            total = before + size
            if size > largest_file:
                raise TooLarge(f"A file may have at most {largest_file // MB} MB.")
            if total > _LARGEST:
                raise TooLarge(f"This archive unpacks to more than {_LARGEST // MB} MB.")
            if total > _RATIO_COUNTS_FROM and total > packed * _HIGHEST_RATIO:
                raise TooLarge(
                    f"This archive unpacks to more than {_HIGHEST_RATIO} times its size."
                )
            stream.write(chunk)
    # Whether it is a program is all that is kept of the permissions.
    target.chmod(0o755 if entry.external_attr >> 16 & stat.S_IXUSR else 0o644)
    return size
