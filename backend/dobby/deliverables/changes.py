"""What each version changed in the file of a person that it is a copy of, as a patch and as lines.

The worker compares them, because only it reaches the sandbox where git is. The web server reads
what was stored.
"""

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from secrets import token_hex
from weakref import WeakValueDictionary

from sqlalchemy import select

from dobby.contract import CodeChanges, FileOrigin, Member, ProjectText
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError, Invalid, NotFound
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxUnavailable
from dobby.sandbox.patches import AFTER, BEFORE, difference
from dobby.sources.extraction.extractor import Extractor
from dobby.sources.projects import cleaned, open_project, read_member, top_folder
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, DeliverableVersionRow, FileRow, JobFileRow

from .comparing import LONGEST_PARAGRAPH, changed_files
from .formats import OFFICE, ending
from .pages import NotReady
from .records import load_record
from .words import words_of

log = logging.getLogger(__name__)

_WAITING_AT_ONCE = 20
_STRIKES = 3  # as with pages: a file that breaks a sandbox which is well is not tried for ever
_LONGEST_TEXT = 2_000_000  # bytes
# git passes over what stands before the first file. Pasting loses the ends that Windows writes, so
# nobody here can know which ones the file has that the patch is for.
_FOR_WINDOWS = b"""\
This was made from text that was pasted. If git says that the patch does not apply, your file has
the line ends of Windows. This applies it and keeps them:
git -c core.autocrlf=true apply changes.patch

"""
# Nobody can read a difference between the bytes of these, so their words are compared.
BY_WORDS = OFFICE | {".pdf", ".odt", ".rtf"}

type _Key = tuple[str, int]  # deliverable and version


@dataclass(frozen=True)
class Original:
    """What a deliverable is a changed copy of."""

    file_id: str
    letter: str
    name: str  # in the job
    sha256: str
    was_pasted: bool = False

    @property
    def is_project(self) -> bool:
        return ending(self.name) == ".zip"


@dataclass(frozen=True)
class _Made:
    patch: bytes | None = None
    changes: CodeChanges | None = None


class Changes:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        sandbox: Sandbox,
        extractor: Extractor,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._sandbox = sandbox
        self._extractor = extractor
        self._making: WeakValueDictionary[_Key, asyncio.Lock] = WeakValueDictionary()
        self._strikes: Counter[_Key] = Counter()

    # --- Making them, in the worker -----------------------------------------------------------

    async def make_waiting(self) -> int:
        """For each version of a changed copy that has not been compared yet."""
        waiting = sorted(await self._waiting(), key=lambda key: self._strikes[key])
        done = 0
        for key in waiting:
            try:
                await self.make(*key)
            except SandboxUnavailable:
                if not (await self._sandbox.status()).ok:
                    break  # the others would fare no better
                self._strikes[key] += 1
                if self._strikes[key] < _STRIKES:
                    continue
                await self._store(key, _Made())
            except NotFound:
                continue  # the job was deleted meanwhile
            except Exception:
                log.exception("Could not compare %s, version %s", *key)
                await self._store(key, _Made())
            self._strikes.pop(key, None)
            done += 1
        return done

    async def make(self, deliverable_id: str, number: int) -> None:
        """Harmless to repeat. Raises `Unavailable` when the sandbox is away."""
        key = (deliverable_id, number)
        async with self._making.setdefault(key, asyncio.Lock()):
            async with self._database.session() as session:
                record = await load_record(session, deliverable_id)
            version = record.version(number)
            if record.row.base_file_id is None or version.changes_at is not None:
                return
            original = await self.original(record.row)
            try:
                if original is None:
                    raise NotFound("What it was made from is no longer part of the job.")
                made = await self._compared(original, record.row.filename, version)
            except SandboxUnavailable:
                raise
            except DobbyError as problem:
                log.warning("Could not compare %s, version %s: %s", *key, problem.message)
                made = _Made()
            await self._store(key, made)

    async def original(self, deliverable: DeliverableRow) -> Original | None:
        """Also when the person has replaced it since: this version was made from it."""
        if deliverable.base_file_id is None:
            return None
        async with self._database.session() as session:
            item = await session.get(JobFileRow, (deliverable.job_id, deliverable.base_file_id))
            file = await session.get(FileRow, deliverable.base_file_id)
        if item is None or file is None:
            return None
        was_pasted = FileOrigin.model_validate(file.origin).how == "pasted"
        return Original(file.id, item.letter, item.path, file.sha256, was_pasted)

    async def top(self, original: Original, sha: str) -> str:
        """The folder in which the patch from the original to that version is applied."""
        if not original.is_project:
            return ""
        both = [self._blobs.path(each) for each in (original.sha256, sha)]
        projects = [await asyncio.to_thread(open_project, path) for path in both]
        return top_folder(member.path for each in projects for member in each.members)

    async def words_given(self, deliverable: DeliverableRow) -> str:
        """The words of what it was made from, empty when it was made from nothing."""
        original = await self.original(deliverable)
        if original is None or original.is_project:
            return ""
        data = await self._blobs.get(original.sha256)
        return await words_of(data, original.name, self._extractor)

    async def _compared(
        self, original: Original, filename: str, version: DeliverableVersionRow
    ) -> _Made:
        by_words = not {ending(original.name), ending(filename)}.isdisjoint(BY_WORDS)
        workspace = f"changes-{version.deliverable_id}-{version.number}-{token_hex(4)}"
        try:
            if by_words:
                await self._put_words(workspace, original, version)
            else:
                for side, sha in ((BEFORE, original.sha256), (AFTER, version.sha256)):
                    await self._put(workspace, side, original, sha)
            top = "" if by_words else await self.top(original, version.sha256)
            found = await difference(self._sandbox, workspace, top)
        finally:
            await self._clear(workspace)
        files, shortened = await asyncio.to_thread(
            changed_files, found.files, found.drawn, *([LONGEST_PARAGRAPH] if by_words else [])
        )
        changes = CodeChanges(against=original.name, files=files, shortened=shortened)
        patch = _FOR_WINDOWS + found.patch if found.patch and original.was_pasted else found.patch
        return _Made(None if by_words else patch, changes)

    async def _put(self, workspace: str, side: str, original: Original, sha: str) -> None:
        """Both sides have the name of the original, which is what a patch for it has to name."""
        path = self._blobs.path(sha)
        if original.is_project:
            archive = await asyncio.to_thread(cleaned, path)
            await self._sandbox.put_archive(workspace, side, archive)
        else:
            await self._sandbox.put(workspace, f"{side}/{original.name}", path)

    async def _put_words(
        self, workspace: str, original: Original, version: DeliverableVersionRow
    ) -> None:
        data = await self._blobs.get(original.sha256)
        before = await words_of(data, original.name, self._extractor)
        stored = version.text_sha256
        after = await self._blobs.get_text(stored) if stored else ""
        for side, words in ((BEFORE, before), (AFTER, after)):
            text = f"{words.rstrip()}\n".encode()
            await self._sandbox.put(workspace, f"{side}/{original.name}", text)

    async def _clear(self, workspace: str) -> None:
        try:
            await self._sandbox.clear(workspace)
        except SandboxUnavailable:
            pass  # it removes unused workspaces by itself

    async def _waiting(self) -> list[_Key]:
        async with self._database.session() as session:
            rows = await session.execute(
                select(DeliverableVersionRow.deliverable_id, DeliverableVersionRow.number)
                .join(DeliverableRow, DeliverableRow.id == DeliverableVersionRow.deliverable_id)
                .where(
                    DeliverableRow.base_file_id.is_not(None),
                    DeliverableVersionRow.changes_at.is_(None),
                )
                .order_by(DeliverableVersionRow.created_at.desc())
                .limit(_WAITING_AT_ONCE)
            )
            return [(deliverable_id, number) for deliverable_id, number in rows]

    async def _store(self, key: _Key, made: _Made) -> None:
        patch = None if made.patch is None else await self._blobs.put(made.patch)
        changes = None
        if made.changes is not None:
            changes = await self._blobs.put_text(made.changes.model_dump_json())
        async with self._database.session() as session:
            row = await session.get(DeliverableVersionRow, key, with_for_update=True)
            owner = await session.get(DeliverableRow, key[0])
            if row is None or owner is None or row.changes_at is not None:
                return  # the job was deleted meanwhile, or another worker was quicker
            row.patch_sha256, row.changes_sha256 = patch, changes
            row.changes_at = self._clock.now()
            data = {"deliverable_id": key[0], "version": key[1]}
            await self._events.append(session, owner.job_id, "changes.ready", data)

    # --- Reading them ---------------------------------------------------------------------------

    async def read(self, job_id: str, deliverable_id: str, number: int) -> CodeChanges:
        version = await self._ready(job_id, deliverable_id, number)
        if version.changes_sha256 is None:
            raise Invalid("These two files could not be compared.")
        return CodeChanges.model_validate_json(await self._blobs.get_text(version.changes_sha256))

    async def patch(self, job_id: str, deliverable_id: str, number: int) -> str:
        """The name in `Blobs` of what `git apply` takes."""
        version = await self._ready(job_id, deliverable_id, number)
        if version.patch_sha256 is None:
            raise NotFound("There is no patch for this kind of file. Download the file itself.")
        return version.patch_sha256

    async def _ready(self, job_id: str, deliverable_id: str, number: int) -> DeliverableVersionRow:
        async with self._database.session() as session:
            record = await load_record(session, deliverable_id, job_id=job_id)
        if record.row.base_file_id is None:
            raise NotFound("This is not a changed copy of a file, so there is nothing to compare.")
        version = record.version(number)
        if version.changes_at is None:
            raise NotReady("The files are being compared. Try again in a moment.")
        return version

    async def files(self, job_id: str, deliverable_id: str, number: int) -> list[Member]:
        """What a program or project consists of. A single file is a project of one."""
        filename, version = await self._version(job_id, deliverable_id, number)
        if ending(filename) != ".zip":
            return [Member(path=filename, size_bytes=version.size_bytes)]
        project = await asyncio.to_thread(open_project, self._blobs.path(version.sha256))
        return list(project.members)

    async def file(self, job_id: str, deliverable_id: str, number: int, path: str) -> ProjectText:
        members = await self.files(job_id, deliverable_id, number)
        member = next((each for each in members if each.path == path), None)
        if member is None:
            raise NotFound(f"There is no {path[:200]} in this version.")
        filename, version = await self._version(job_id, deliverable_id, number)
        if member.size_bytes > _LONGEST_TEXT:
            text = None
        else:
            stored = self._blobs.path(version.sha256)
            if ending(filename) == ".zip":
                data = await asyncio.to_thread(read_member, stored, path, _LONGEST_TEXT)
            else:
                data = await self._blobs.get(version.sha256)
            text = _text(data)
        return ProjectText(path=path, text=text, size_bytes=member.size_bytes)

    async def _version(
        self, job_id: str, deliverable_id: str, number: int
    ) -> tuple[str, DeliverableVersionRow]:
        async with self._database.session() as session:
            record = await load_record(session, deliverable_id, job_id=job_id)
        return record.row.filename, record.version(number)


def _text(data: bytes) -> str | None:
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
