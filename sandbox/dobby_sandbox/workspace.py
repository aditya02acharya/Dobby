"""One directory per job: `files` for the job's programs, `results` for what the service made."""

import heapq
import logging
import os
import shutil
import time
from pathlib import Path

from .archives import Unpacked, unpack
from .errors import NoSpace, NotAllowed, NotFound, TooLarge
from .models import ChangedFile, FileInfo, FileList, ResultFile
from .settings import Settings
from .tree import Stamp, Tree, has_room, new_name, remove, reopen

_MAX_LISTED = 5000
_MAX_CHANGES = 20_000
_SETTLED_NS = 2_000_000_000  # a file changed twice within one tick of the clock looks the same
_log = logging.getLogger("dobby.sandbox")


type Hashes = dict[Stamp, str]


class Workspace:
    """`hashes` are those of an earlier listing. No program can set the time of a change back, so
    a file with the same stamp is the same file."""

    def __init__(self, root: Path, hashes: Hashes | None = None) -> None:
        self.root = root
        self._hashes = {} if hashes is None else hashes
        self.files = Tree(root / "files")
        self.results = Tree(root / "results")

    def snapshot(self) -> dict[str, Stamp]:
        return {entry.path: entry.stamp for entry in self.files.entries()}

    def changes_since(self, before: dict[str, Stamp]) -> tuple[list[ChangedFile], int]:
        """What changed, and how many more did. Files deep down in folders are left out first,
        since those are packages and caches more often than work."""
        after = self.snapshot()
        changed = [
            ChangedFile(
                path=path, change="modified" if path in before else "created", size=stamp[1]
            )
            for path, stamp in after.items()
            if before.get(path) != stamp
        ]
        gone = [ChangedFile(path=path, change="deleted") for path in before if path not in after]
        found = changed + gone
        if len(found) > _MAX_CHANGES:
            found = heapq.nsmallest(_MAX_CHANGES, found, key=lambda file: file.path.count("/"))
        left_out = len(changed) + len(gone) - len(found)
        return sorted(found, key=lambda file: file.path), left_out

    def listing(self) -> FileList:
        files: list[FileInfo] = []
        total = 0
        truncated = False
        hashes: Hashes = {}
        for entry in self.files.entries():
            total += entry.size
            if len(files) >= _MAX_LISTED:
                truncated = True
                continue
            stamp, digest = entry.stamp, self._hashes.get(entry.stamp)
            if digest is None:
                try:
                    stamp, digest = self.files.stamped_sha256(entry.path)
                except NotFound, NotAllowed:
                    truncated = True  # unreadable, or a name that is not UTF-8
                    continue
            if time.time_ns() - stamp[-1] > _SETTLED_NS:
                hashes[stamp] = digest
            files.append(FileInfo(path=entry.path, size=entry.size, sha256=digest))
        self._hashes.clear()
        self._hashes.update(hashes)
        return FileList(files=files, total_bytes=total, truncated=truncated)

    def new_result(self) -> str:
        result_id = new_name()
        (self.root / "results" / result_id).mkdir()
        return result_id

    def result_file(self, result_id: str, name: str) -> ResultFile:
        path = f"{result_id}/{name}"
        with self.results.open(path) as stream:
            size = os.fstat(stream.fileno()).st_size
        return ResultFile(name=name, size=size, sha256=self.results.sha256(path))


class Workspaces:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._root = settings.workspaces / "jobs"
        self._incoming = settings.workspaces / "incoming"
        self._hashes: dict[str, Hashes] = {}  # by job

    def prepare(self) -> None:
        self._reopen()
        for leftovers in (self._incoming, self._settings.scratch):
            remove(leftovers)
        for folder in (self._root, self._incoming, self._settings.scratch):
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _reopen(self, *folders: Path) -> None:
        settings = self._settings
        reopen(settings.workspaces, settings.scratch, self._root, self._incoming, *folders)

    def open(self, job: str) -> Workspace:
        """The job's workspace, created when it is new. Marks it as in use."""
        root = self._root / job
        folders = root, root / "files", root / "results"
        self._reopen(*folders)
        for folder in folders:
            folder.mkdir(exist_ok=True, mode=0o700)
        os.utime(root)
        return Workspace(root, self._hashes.setdefault(job, {}))

    def existing(self, job: str) -> Workspace:
        """The job's workspace, or NotFound. It may be removed at any moment, also during this, and
        must not come back then."""
        root = self._root / job
        try:
            self._reopen()
            os.utime(root)
            self._reopen(root, root / "files", root / "results")
        except FileNotFoundError:
            raise NotFound(f"There is no workspace for job {job!r}.", job=job) from None
        return Workspace(root, self._hashes.setdefault(job, {}))

    def upload_path(self) -> Path:
        return self._incoming / new_name()

    def unpack_in(self, workspace: Workspace, archive: Path, path: str) -> Unpacked:
        """Unpack a zip and put the result in the place of a folder. When it is refused, or there
        is no room for it, that folder stays as it was."""
        folder, old = self.upload_path(), self.upload_path()
        try:
            unpacked = unpack(
                archive,
                folder,
                largest_file=self._settings.max_file_bytes,
                check_room=lambda size: self.check_space(workspace, size),
            )
            workspace.files.swap_in(folder, path, old)
        finally:
            remove(folder)
            remove(old)
        return unpacked

    def check_space(self, workspace: Workspace, adding: int = 0) -> None:
        limit = self._settings.max_job_bytes
        if workspace.files.size() + adding > limit:
            raise TooLarge(
                f"This workspace would grow past its limit of {limit // 2**20} MB. "
                "Delete files that are no longer needed.",
                limit_bytes=limit,
            )
        settings = self._settings
        if not has_room(
            settings.workspaces, settings.min_free_bytes + adding, settings.min_free_files
        ):
            raise NoSpace("The sandbox volume is almost full. Delete old workspaces.")

    def has_space(self, workspace: Workspace) -> bool:
        try:
            self.check_space(workspace)
        except TooLarge, NoSpace:
            return False
        return True

    def free_bytes(self) -> int:
        return shutil.disk_usage(self._settings.workspaces).free

    def remove(self, job: str) -> bool:
        root = self._root / job
        self._hashes.pop(job, None)
        self._reopen(root)
        if not root.is_dir():
            return False
        # Renamed first, so that a job started again with this id gets a clean directory.
        doomed = self.upload_path()
        root.rename(doomed)
        remove(doomed)
        return True

    def reap(self, busy: set[str]) -> list[str]:
        """Remove workspaces and results that nobody has used for longer than their lifetime."""
        now = time.time()
        removed = []
        for root in list(self._root.iterdir()):
            if root.name in busy:
                continue
            try:
                if now - root.stat().st_mtime > self._settings.workspace_ttl_s:
                    self.remove(root.name)
                    removed.append(root.name)
                    continue
                self._reopen(root, root / "results")
                for result in list((root / "results").iterdir()):
                    if now - result.stat().st_mtime > self._settings.result_ttl_s:
                        remove(result)
            except OSError as error:
                _log.warning("Workspace %s was not tidied: %s", root.name, error)
        return removed
