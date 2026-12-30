"""File access inside one directory that untrusted programs can change at the same moment.

Every path is walked one component at a time from an open directory, never following a symbolic
link, so swapping a directory for a link cannot lead the service outside.
"""

import errno
import hashlib
import os
import secrets
import shutil
import stat
from collections.abc import Generator, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path

from .errors import Conflict, NotAllowed, NotFound

_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_CHUNK = 1024 * 1024
type Stamp = tuple[int, int, int, int]  # inode, size, modified, changed


@dataclass(frozen=True)
class Entry:
    path: str
    size: int
    stamp: Stamp


def split(path: str) -> list[str]:
    """Check a path relative to the workspace and return its components."""
    parts = [part for part in path.split("/") if part not in ("", ".")]
    too_long = len(path) > 1024 or any(len(part.encode()) > 255 for part in parts)
    if path.startswith("/") or "\0" in path or ".." in parts or not parts or too_long:
        raise NotAllowed(f"{path!r} is not a path inside the workspace.", path=path)
    return parts


class Tree:
    def __init__(self, root: Path) -> None:
        self.root = root

    @contextmanager
    def _directory(self, parts: list[str], create: bool = False) -> Generator[int]:
        current = os.open(self.root, _DIRECTORY)
        try:
            for part in parts:
                if create:
                    with suppress(FileExistsError):
                        os.mkdir(part, 0o755, dir_fd=current)
                following = os.open(part, _DIRECTORY, dir_fd=current)
                os.close(current)
                current = following
            yield current
        finally:
            os.close(current)

    @contextmanager
    def _parent(self, path: str, create: bool = False) -> Generator[tuple[int, str]]:
        *folders, name = split(path)
        try:
            with self._directory(folders, create) as folder:
                yield folder, name
        except FileNotFoundError:
            raise NotFound(f"There is no file {path!r} in this workspace.", path=path) from None
        except OSError as error:
            if error.errno in (errno.ELOOP, errno.ENOTDIR):
                raise NotAllowed(f"{path!r} passes through a link or a file.", path=path) from None
            if error.errno in (errno.EACCES, errno.EPERM):
                message = f"The permissions of {path!r} do not allow this. Change them with chmod."
                raise NotAllowed(message, path=path) from None
            if error.errno == errno.ENXIO:  # a socket that a program left behind
                raise NotFound(f"{path!r} is not a regular file.", path=path) from None
            if error.errno in (errno.EISDIR, errno.ENOTEMPTY):
                raise Conflict(f"{path!r} is a folder.", path=path) from None
            raise

    def open(self, path: str) -> BufferedReader:
        with self._parent(path) as (folder, name):
            # Without O_NONBLOCK a named pipe left in the workspace would hang the service.
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
            stream = os.fdopen(os.open(name, flags, dir_fd=folder), "rb")
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            stream.close()
            raise NotFound(f"{path!r} is not a regular file.", path=path)
        return stream

    def move_in(self, source: Path, path: str) -> None:
        """Put a finished file in place in one step, so that readers never see half of it."""
        with self._parent(path, create=True) as (folder, name):
            os.rename(source, name, dst_dir_fd=folder)

    def swap_in(self, source: Path, path: str, old: Path) -> None:
        """Put a finished folder where `path` is, and what was there at `old`."""
        with self._parent(path, create=True) as (folder, name):
            with suppress(FileNotFoundError):
                os.rename(name, old, src_dir_fd=folder)
            os.rename(source, name, dst_dir_fd=folder)

    def delete(self, path: str) -> None:
        with self._parent(path) as (folder, name):
            if stat.S_ISDIR(os.stat(name, dir_fd=folder, follow_symlinks=False).st_mode):
                shutil.rmtree(name, dir_fd=folder)
            else:
                os.unlink(name, dir_fd=folder)

    def entries(self) -> Iterator[Entry]:
        """Regular files only, sorted within each folder. Links are never followed."""
        try:
            yield from self._entries()
        except FileNotFoundError:  # only the root itself: the walk passes over what is gone below
            raise NotFound("This workspace was removed.") from None

    def _entries(self) -> Iterator[Entry]:
        for folder, folders, names, descriptor in os.fwalk(self.root, follow_symlinks=False):
            folders.sort()
            for name in sorted(names):
                try:
                    info = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    path = str((Path(folder) / name).relative_to(self.root))
                    # Old archives hold names that are not UTF-8, which JSON cannot carry.
                    path = os.fsencode(path).decode(errors="replace")
                    yield Entry(path, info.st_size, _stamp(info))

    def size(self) -> int:
        return sum(entry.size for entry in self.entries())

    def sha256(self, path: str) -> str:
        with self.open(path) as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def stamped_sha256(self, path: str) -> tuple[Stamp, str]:
        """With the stamp of the very file that was read, as it was before."""
        with self.open(path) as stream:
            stamp = _stamp(os.fstat(stream.fileno()))
            return stamp, hashlib.file_digest(stream, "sha256").hexdigest()


def _stamp(info: os.stat_result) -> Stamp:
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def new_name() -> str:
    return secrets.token_hex(8)


def chunks(stream: BufferedReader, size: int) -> Iterator[bytes]:
    """The first `size` bytes, even when a running program is adding to the file."""
    with stream:
        while size > 0 and (chunk := stream.read(min(size, _CHUNK))):
            size -= len(chunk)
            yield chunk


def has_room(folder: Path, free_bytes: int, free_files: int) -> bool:
    """Whether the volume still has this much. Empty files use it up as well: a disk can hold only
    so many, and everything else on it shares that number."""
    volume = os.statvfs(folder)
    counts_files = volume.f_files > 0  # some file systems have no such limit
    return volume.f_bavail * volume.f_frsize >= free_bytes and (
        not counts_files or volume.f_favail >= free_files
    )


def reopen(*folders: Path) -> None:
    """Undo chmod by a confined program: Landlock lets it close folders it cannot even read."""
    for folder in folders:
        if folder.is_dir():
            folder.chmod(0o700)


def remove(root: Path) -> None:
    """Delete a folder of an ended program, even when it made parts of it unreadable. A file or a
    link in its place goes as well."""
    if root.is_symlink() or root.is_file():
        root.unlink(missing_ok=True)
        return
    for folder, folders, _ in os.walk(root):
        for path in (Path(folder), *(Path(folder) / name for name in folders)):
            if not path.is_symlink():
                with suppress(OSError):
                    path.chmod(0o700)
    shutil.rmtree(root, ignore_errors=True)
