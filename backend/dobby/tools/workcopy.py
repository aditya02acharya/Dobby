"""The copies of what is to be changed, in `work/`.

What a person gave stays as it is in `supplied/`. Each item to be changed also lies in `work/`, a
file under its name and a project as a folder, and there the agent changes it. The sandbox forgets
a workspace after some days, and then the work of a long job would be gone. So what programs
changed there is stored as a patch, and the copy is made again from the original and that patch.
"""

import asyncio
import logging
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from secrets import token_hex
from weakref import WeakValueDictionary

from sqlalchemy import func, select, tuple_

from dobby.contract import MaterialUse
from dobby.core.errors import DobbyError
from dobby.deliverables.present import put_back
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import CouldNotProcess, SandboxRefused, SandboxUnavailable
from dobby.sandbox.models import ExecResult
from dobby.sandbox.noise import SCRATCH
from dobby.sandbox.patches import AFTER, BEFORE, apply, patch
from dobby.sources.material_rows import Item, items_of, unpacked
from dobby.sources.projects import LEFT_OUT, cleaned
from dobby.sources.quotable import why_not_read
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import (
    DeliverableRow,
    DeliverableVersionRow,
    EventRow,
    JobFileRow,
    JobRow,
)

from .workspace import SUPPLIED

log = logging.getLogger(__name__)

WORK = "work"
_SECONDS = 300
_NOBODY_KNOWS = -1  # no lease has this number
# A program that reads and writes a text as text changes the end of every line of a file from
# Windows. Nobody could see then what was changed, and the patch would fit nothing. Where only
# that is different, somebody wanted it. A shell script does not run with such ends.
_SAME_LINE_ENDS = r"""
import re, sys
from pathlib import Path

LONE, MARK = re.compile(rb"(?<!\r)\n"), b"\xef\xbb\xbf"

def words(data):
    return data.removeprefix(MARK).replace(b"\r\n", b"\n")

before, after = map(Path, sys.argv[1:])
pairs = [(before, after)]
if before.is_dir():
    pairs = [(each, after / each.relative_to(before)) for each in before.rglob("*")]
for was, now in pairs:
    if was.is_dir() or now.is_symlink() or not now.is_file() or now.stat().st_size > 20_000_000:
        continue
    old, new = was.read_bytes(), now.read_bytes()
    if b"\0" in old or words(old) == words(new) or re.match(rb"#!.*sh\b", old):
        continue
    same = new
    if b"\r\n" in old and not LONE.search(old):
        same = LONE.sub(b"\r\n", same)
    if old.startswith(MARK) and not same.startswith(MARK):
        same = MARK + same
    if same != new:
        now.write_bytes(same)
"""
_WENT_BACK = select(func.max(EventRow.seq)).where(EventRow.type == "round.restored")


def copy_path(item: Item) -> str:
    """Where the copy lies that may be changed."""
    return f"{WORK}/{unpacked(item.name)}"


async def put_item(sandbox: Sandbox, blobs: Blobs, space: str, path: str, item: Item) -> None:
    """A file as it was given, a project without what a program makes again."""
    await put_content(sandbox, blobs, space, path, item.file.sha256, is_project=item.is_archive)


async def put_content(
    sandbox: Sandbox, blobs: Blobs, space: str, path: str, sha256: str, *, is_project: bool
) -> None:
    if is_project:
        await sandbox.put_archive(space, path, await cleaned_archive(blobs, sha256))
    else:
        await sandbox.put(space, path, blobs.path(sha256))


async def lay_out(
    sandbox: Sandbox,
    blobs: Blobs,
    space: str,
    items: Sequence[Item],
    instead: Mapping[str, str] | None = None,
) -> None:
    """The folder of a job as it is before any program has run, in a workspace of its own.
    `instead` are the hashes of what stands in the place of an original, by its file id."""
    for item in items:
        if why_not_read(item.row):
            continue
        is_changed = item.use == MaterialUse.CHANGE
        path = copy_path(item) if is_changed else f"{SUPPLIED}/{unpacked(item.name)}"
        sha = (instead or {}).get(item.file.id, item.file.sha256)
        await put_content(sandbox, blobs, space, path, sha, is_project=item.is_archive)


class WorkCopies:
    def __init__(self, database: Database, blobs: Blobs, sandbox: Sandbox) -> None:
        self._database = database
        self._blobs = blobs
        self._sandbox = sandbox
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._followed = set[int]()  # events of going back
        # Jobs whose every change is stored, with the lease that this is known for. After another
        # worker had the job, or this one began anew, nobody knows what programs did meanwhile.
        self._all_stored = dict[str, int | None]()
        self._to_settle = set[str]()  # jobs in which a change may not be stored

    async def ensure(self, job_id: str) -> str:
        """Every item that is to be changed lies in `work/`, as programs left it. Returns in words
        what could not be put there."""
        async with self._lock(job_id):
            async with self._database.session() as session:
                items = await items_of(session, job_id)
                every = (
                    await session.scalars(select(JobFileRow).where(JobFileRow.job_id == job_id))
                ).all()
                went_back = await session.scalar(_WENT_BACK.where(EventRow.job_id == job_id))
            wanted = [item for item in items if _is_worked_on(item)]
            if went_back and went_back not in self._followed:
                try:
                    await self._go_back(job_id, wanted)
                except SandboxRefused as error:
                    return (
                        f"{WORK} holds what came after the round you are back at. {error.message}"
                    )
                self._followed.add(went_back)
            if not wanted and not any(row.work_patch_sha256 for row in every):
                return ""
            there = await self._there(job_id, [unpacked(row.path) for row in every])
            for row in every:
                if why_not_read(row) and unpacked(row.path) in there:
                    await self._sandbox.delete(job_id, f"{WORK}/{unpacked(row.path)}")
            problems = [
                await self._restore(job_id, item)
                for item in wanted
                if unpacked(item.name) not in there
            ]
        return " ".join(filter(None, problems))

    async def keep(
        self, job_id: str, changed: Collection[str] | None = None, *, epoch: int | None = None
    ) -> None:
        """Stores what differs from the originals now. `changed` are the paths that a program
        changed, where they are known: nothing else has to be compared, once every earlier change
        is known to be stored."""
        async with self._lock(job_id):
            if self._all_stored.pop(job_id, _NOBODY_KNOWS) != epoch:
                changed = None
            self._to_settle.discard(job_id)  # first, as a program may be broken off meanwhile
            if changed is None or any(path.startswith(f"{WORK}/") for path in changed):
                try:
                    await self._keep(job_id, changed, epoch)
                except BaseException:
                    self.not_kept(job_id)
                    raise
            if job_id not in self._to_settle:
                self._all_stored[job_id] = epoch

    def not_kept(self, job_id: str) -> None:
        """A program may have changed something, and nobody could look what. The next `keep`
        compares everything."""
        self._all_stored.pop(job_id, None)
        self._to_settle.add(job_id)

    async def settle(self, job_id: str, *, epoch: int) -> None:
        """Tries once more what could not be stored, in case no other program follows. Never a
        reason to end the work."""
        if job_id not in self._to_settle:
            return
        try:
            if not await self.ensure(job_id):  # as before a program: somebody may have gone back
                await self.keep(job_id, epoch=epoch)
                return
        except SandboxUnavailable:
            return  # after the next step it may be back
        except (DobbyError, OSError) as error:
            log.warning("Changes in the copies of %s could not be stored: %s", job_id, error)
        # It would be refused after every step, and comparing can take minutes. The next program
        # still has everything compared.
        self._to_settle.discard(job_id)

    async def _keep(self, job_id: str, changed: Collection[str] | None, epoch: int | None) -> None:
        async with self._database.session() as session:
            items = [item for item in await items_of(session, job_id) if _is_worked_on(item)]
        if not items:
            return
        there = await self._there(job_id, [unpacked(item.name) for item in items])
        refused: SandboxRefused | None = None
        for item in items:
            if unpacked(item.name) not in there:
                continue  # a copy that is gone is made again as it was
            if changed is not None and not _touches(changed, copy_path(item)):
                continue
            try:
                await self._store(job_id, item, epoch)
            except SandboxRefused as error:  # too large, for example: the others are still stored
                refused = error
        if refused:
            raise refused

    async def keep_line_ends(self, job_id: str, item: Item, path: str) -> None:
        """Gives a changed copy at `path` the line ends of the original again."""
        original = f"{SCRATCH}{token_hex(8)}"
        try:
            await put_item(self._sandbox, self._blobs, job_id, original, item)
            script = 'exec python3 -c "$1" "$2" "$3"'
            await self._run(job_id, script, _SAME_LINE_ENDS, original, path)
        finally:
            await self._tidy(job_id, original)

    async def _store(self, job_id: str, item: Item, epoch: int | None = None) -> None:
        found = await self._difference(job_id, item)
        sha = await self._blobs.put(found) if found else None
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id, with_for_update={"key_share": True})
            row = await session.get(JobFileRow, (job_id, item.file.id))
            if job and row and epoch in (None, job.epoch):
                row.work_patch_sha256 = sha

    def _lock(self, job_id: str) -> asyncio.Lock:
        """Several agents of a job work at once, in one worker. Without it, one could put a copy
        there anew that another has begun to change."""
        return self._locks.setdefault(job_id, asyncio.Lock())

    async def _go_back(self, job_id: str, items: Sequence[Item]) -> None:
        """Somebody went back to an earlier round, so the copies hold what came later. Each starts
        from the version that stands now, or from the original where there was none."""
        async with self._database.session() as session:
            versions = await put_back(session, job_id)
            rows = await session.execute(
                select(DeliverableRow.base_file_id, DeliverableVersionRow.sha256)
                .join(DeliverableVersionRow)
                .where(DeliverableRow.job_id == job_id)
                .where(
                    tuple_(DeliverableRow.id, DeliverableVersionRow.number).in_(
                        list(versions.items())
                    )
                )
            )
            stands = {file_id: sha for file_id, sha in rows if file_id}
        for item in items:
            if item.row.work_patch_sha256 is None:  # otherwise it was changed since
                sha = stands.get(item.file.id, item.file.sha256)
                await self._put(job_id, item, sha)
                await self._store(job_id, item)

    async def _there(self, job_id: str, names: Sequence[str]) -> frozenset[str]:
        """Which of these are in `work/`. Asked one by one, because a list of all files may be
        cut, and what is not seen there is put there anew."""
        script = """for name; do [ -e "$name" ] || [ -L "$name" ] && echo 1 || echo 0; done"""
        paths = [f"{WORK}/{name}" for name in names]
        found = await self._run(job_id, script, *paths)
        said = found.stdout.split()
        return frozenset(name for name, there in zip(names, said, strict=True) if there == "1")

    async def _restore(self, job_id: str, item: Item) -> str:
        path = copy_path(item)
        try:
            problem = await self._put(job_id, item, item.file.sha256, item.row.work_patch_sha256)
        except DobbyError as error:
            if error.status >= 500:
                raise
            return f"{path} could not be put there. {error.message}"
        if problem:
            return f"{path} is as it was given: what programs changed in it could not be restored."
        return ""

    async def _put(self, job_id: str, item: Item, sha256: str, changes: str | None = None) -> str:
        """Made aside and moved there when it is whole. If the sandbox went away half way, the
        changes would otherwise be missing from a copy that looks finished. Returns why the
        `changes` do not fit."""
        aside = f"{SCRATCH}{token_hex(8)}"
        made = aside if item.is_archive else f"{aside}/{item.name}"
        problem = ""
        try:
            is_project = item.is_archive
            await put_content(
                self._sandbox, self._blobs, job_id, made, sha256, is_project=is_project
            )
            if changes:
                file = f"{aside}.patch"
                await self._sandbox.put(job_id, file, self._blobs.path(changes))
                problem = await apply(self._sandbox, job_id, aside, file)
            script = 'mkdir -p "$(dirname "$2")" && rm -rf -- "$2" && mv -T -- "$1" "$2"'
            await self._run(job_id, script, made, copy_path(item))
        finally:
            await self._tidy(job_id, aside, f"{aside}.patch")
        return problem

    async def _difference(self, job_id: str, item: Item) -> bytes:
        folder = f"{SCRATCH}{token_hex(8)}"
        before, after = f"{folder}/{BEFORE}", f"{folder}/{AFTER}"
        try:
            if item.is_archive:
                await put_item(self._sandbox, self._blobs, job_id, before, item)
                # What a program makes again may be large, and is not copied.
                left_out = [f"--exclude={name}" for name in sorted(LEFT_OUT)]
                script = (
                    'set -o pipefail; from=$1 to=$2; shift 2; mkdir -p "$to" && '
                    'tar -C "$from" "$@" -cf - . | tar -C "$to" -xf -'
                )
                await self._run(job_id, script, copy_path(item), after, *left_out)
            else:
                path = f"{before}/{item.name}"
                await put_item(self._sandbox, self._blobs, job_id, path, item)
                script = 'mkdir -p "$(dirname "$2")" && cp -a -- "$1" "$2"'
                await self._run(job_id, script, copy_path(item), f"{after}/{item.name}")
            return await patch(self._sandbox, job_id, folder)
        finally:
            await self._tidy(job_id, folder)

    async def _run(self, job_id: str, script: str, *arguments: str) -> ExecResult:
        """Raises when it does not end well: a copy that is not whole looks like files that
        somebody deleted."""
        argv = ["bash", "-c", script, "copy", *arguments]
        found = await self._sandbox.exec(job_id, argv, timeout=_SECONDS)
        if not found.ok:
            why = (found.stderr.strip().splitlines() or [""])[-1][:300]
            raise CouldNotProcess(f"The copies in {WORK} could not be looked into. {why}".strip())
        return found

    async def _tidy(self, job_id: str, *paths: str) -> None:
        with suppress(SandboxUnavailable):  # then the next program finds them, and no harm done
            for path in paths:
                await self._sandbox.delete(job_id, path)


async def cleaned_archive(blobs: Blobs, sha256: str) -> bytes:
    return await asyncio.to_thread(cleaned, blobs.path(sha256))


def _is_worked_on(item: Item) -> bool:
    return item.use == MaterialUse.CHANGE and not why_not_read(item.row)


def _touches(changed: Collection[str], path: str) -> bool:
    return any(each == path or each.startswith(f"{path}/") for each in changed)
