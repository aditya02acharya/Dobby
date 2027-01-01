"""Deliverables and their versions: what the agent writes and what people change in it."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, replace

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    Deliverable,
    DeliverableContent,
    DeliverableKind,
    DeliverableVersion,
    Person,
    Used,
    VersionCreate,
    VersionDiff,
)
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, NotFound
from dobby.evidence.marks import claim_marks
from dobby.sandbox.client import Sandbox
from dobby.sources.extraction.extractor import Extractor
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, DeliverableVersionRow

from .content_block import content_of
from .exports.exporter import export_name
from .formats import (
    MARKDOWN,
    ending,
    formats_of,
    media_type,
    safe_filename,
    usually_used,
)
from .intake import Draft, Intake
from .locks import released_locks, settled
from .originals import Loaded, Originals
from .pages import Pages, Pdf
from .passages import compare
from .present import present
from .records import Record, free_name, load_record, load_records, lock_job
from .versions import AGENT, Versions, Writing
from .words import as_text, previews


@dataclass(frozen=True)
class ExportedFile:
    """The file is in `Blobs` under `sha256`, and the same content always has the same hash."""

    filename: str
    media_type: str
    sha256: str
    notes: int  # how many numbered source notes it has


class Deliverables:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        sandbox: Sandbox,
        extractor: Extractor,
        originals: Originals,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._versions = Versions(database, events, blobs, clock, extractor)
        self._intake = Intake(sandbox)
        self._originals = originals
        self._pages = Pages(database, events, blobs, clock, sandbox, self._originals)

    # --- Making versions ---------------------------------------------------------------------

    async def create(
        self,
        job_id: str,
        kind: DeliverableKind,
        title: str,
        filename: str = "",
        *,
        used: Used | None = None,
    ) -> Deliverable:
        """A deliverable without content yet. An empty `filename` is made from the title."""
        async with self._database.session() as session:
            row = await self.add(session, job_id, kind, title, filename, used=used)
        return Record(row).as_contract()

    async def add(
        self,
        session: AsyncSession,
        job_id: str,
        kind: DeliverableKind,
        title: str,
        filename: str = "",
        *,
        used: Used | None = None,
        base_file_id: str | None = None,
        look_file_id: str | None = None,
        repairs: bool = False,
        covers_file_ids: Sequence[str] = (),
    ) -> DeliverableRow:
        """The same in the caller's transaction, with what it promises about the material: to be a
        changed copy of one item, to look like another, to repair what was broken, or to deal with
        all of `covers_file_ids`. Without `used`, the name of the file says where it is used."""
        title = " ".join(title.split()) or "Untitled"
        name = safe_filename(filename or title, kind)
        await lock_job(session, job_id)
        row = DeliverableRow(
            job_id=job_id,
            kind=kind,
            title=title,
            filename=await free_name(session, job_id, name),
            media_type=media_type(name),
            used=used or usually_used(name),
            base_file_id=base_file_id,
            look_file_id=look_file_id,
            repairs=repairs,
            covers_file_ids=list(covers_file_ids),
            created_at=self._clock.now(),
        )
        session.add(row)
        data = {"deliverable_id": row.id, "kind": kind, "title": title, "filename": row.filename}
        await self._events.append(session, job_id, "deliverable.added", data)
        return row

    async def promise(
        self,
        job_id: str,
        deliverable_id: str,
        *,
        base_file_id: str | None = None,
        look_file_id: str | None = None,
        used: Used | None = None,
        beside: str | None = None,
    ) -> None:
        """What only turns out during the work. None leaves that promise as it is."""
        async with self._database.session() as session:
            record = await load_record(session, deliverable_id, job_id=job_id, lock=True)
            row = record.row
            row.base_file_id = base_file_id or row.base_file_id
            if look_file_id and look_file_id != row.look_file_id:
                row.look_file_id = look_file_id
                if row.current_version:
                    record.version().rendered_at = None  # the same words look different now
            row.used = used or row.used
            row.beside = row.beside if beside is None else beside
            data = {"deliverable_id": row.id}
            await self._events.append(session, job_id, "deliverable.promised", data)

    async def same(self, job_id: str, deliverable_id: str, other_id: str) -> None:
        """One is another form of the other, which stands for both. Never a chain: what already
        belonged to either belongs to that one as well."""
        async with self._database.session() as session:
            await lock_job(session, job_id)
            rows = {each.id: each for each in await present(session, job_id)}
            if not {deliverable_id, other_id} <= rows.keys():
                raise NotFound("There is no such deliverable in this job.")
            main = rows[other_id].same_as or other_id
            if main not in rows:
                main = other_id
            rows[main].same_as = None
            if main == deliverable_id:
                return
            for row in rows.values():
                if deliverable_id in (row.id, row.same_as) and row.id != main:
                    row.same_as = main
            data = {"deliverable_id": deliverable_id}
            await self._events.append(session, job_id, "deliverable.promised", data)

    async def put_first(self, job_id: str, deliverable_id: str) -> None:
        """Of several forms of one thing, this one stands for the others from now on."""
        async with self._database.session() as session:
            await lock_job(session, job_id)
            rows = {each.id: each for each in await present(session, job_id)}
            before = rows[deliverable_id].same_as
            if before is None:
                return
            for row in rows.values():
                if before in (row.id, row.same_as):
                    row.same_as = None if row.id == deliverable_id else deliverable_id
            data = {"deliverable_id": deliverable_id}
            await self._events.append(session, job_id, "deliverable.promised", data)

    async def write(
        self,
        job_id: str,
        deliverable_id: str,
        data: bytes,
        author: str = AGENT,
        note: str = "",
        base_version: int | None = None,
        filename: str = "",
    ) -> DeliverableVersion:
        """Store a version, which never changes afterwards. A `filename` given with the first one
        replaces the name it was promised under.

        `base_version` is the one the writer started from. When a person changed the deliverable
        since, both changes are merged and theirs wins. Raises `LockedPassageMissing` when the
        agent dropped wording a person locked. The same content again is not a new version.
        """
        record = await self._record(job_id, deliverable_id)
        if filename and not record.versions:
            await self._rename(record, safe_filename(filename, record.row.kind))
        kept = await self._versions.pictures(record)
        draft = await self._intake.draft(job_id, record.row.filename, data, kept)
        return await self._versions.write(record, Writing(author, note, base_version, draft))

    async def write_from_workspace(
        self,
        job_id: str,
        deliverable_id: str,
        path: str,
        author: str = AGENT,
        note: str = "",
        base_version: int | None = None,
        copy_of: str = "",
    ) -> DeliverableVersion:
        """Store a file from the job's sandbox workspace. A folder becomes a zip: a website, or
        the changed copy of a project. `copy_of` is the file name of the original."""
        record = await self._record(job_id, deliverable_id)
        collected = await self._intake.collect(job_id, path, is_copy=bool(copy_of))
        if copy_of and (ending(collected.name) == ".zip") != (ending(copy_of) == ".zip"):
            raise Invalid(
                f"{copy_of} is a project. Register the folder with all of it."
                if ending(copy_of) == ".zip"
                else f"{copy_of} is one file. Register the changed file itself, and anything new "
                "beside it without `changes`."
            )
        if not record.versions:
            await self._rename(record, collected.name)  # only now is it known what the file is
        elif ending(collected.name) != ending(record.row.filename):
            raise Invalid(
                f"{path} is another kind of file than {record.row.filename}. Register it under "
                "its own name to deliver both, or convert it first."
            )
        kept = await self._versions.pictures(record)
        draft = await self._intake.draft(job_id, record.row.filename, collected.data, kept)
        return await self._versions.write(record, Writing(author, note, base_version, draft))

    async def edit(
        self, job_id: str, deliverable_id: str, edit: VersionCreate, person: Person
    ) -> Deliverable:
        """Store a person's own edit, and lock what they changed unless they say otherwise."""
        record = await self._record(job_id, deliverable_id)
        current = await self._blobs.get(record.version().sha256)
        if as_text(current, record.row.filename) is None:
            raise Invalid(
                f"{record.row.filename} cannot be edited as text. Download it, change it, and add "
                "it to the job as a file."
            )
        draft = Draft(
            edit.text.replace("\r\n", "\n").encode(), await self._versions.pictures(record)
        )
        writing = Writing(person.name, edit.note, edit.base_version, draft, edit.lock_changes)
        await self._versions.write(record, writing)
        return (await self._record(job_id, deliverable_id)).as_contract()

    async def settle(
        self, job_id: str, deliverable_id: str, text: str, person: Person
    ) -> Deliverable:
        """Keep wording that is there already, word for word, in every later version."""
        async with self._database.session() as session:
            record = await load_record(session, deliverable_id, job_id=job_id, lock=True)
            sha = record.version().text_sha256
            current = await self._blobs.get_text(sha) if sha else ""
            now = self._clock.now()
            if locks := settled(record.row, text, current, record.locks, person.name, now):
                session.add_all(locks)
                note = f"{person.name} settled the wording of a passage"
                await self._versions.announce_passages(session, record, note, person.name)
        return (await self._record(job_id, deliverable_id)).as_contract()

    async def unlock(
        self, job_id: str, deliverable_id: str, lock_id: str, person: Person
    ) -> Deliverable:
        async with self._database.session() as session:
            record = await load_record(session, deliverable_id, job_id=job_id, lock=True)
            lock = next((each for each in record.locks if each.id == lock_id), None)
            if lock is None:
                raise NotFound("That passage is not locked any more.")
            await session.delete(lock)
            note = f"{person.name} released a passage"
            await self._versions.announce_passages(session, record, note, person.name)
        record.locks.remove(lock)
        return record.as_contract()

    # --- Reading ---------------------------------------------------------------------------------

    async def of_job(self, job_id: str) -> list[Deliverable]:
        """Every deliverable with its versions and locked passages."""
        async with self._database.session() as session:
            return [record.as_contract() for record in await load_records(session, job_id)]

    async def for_the_agent(self, job_id: str) -> list[Deliverable]:
        """The same without the passages that a person allowed it to change in this round."""
        deliverables = await self.of_job(job_id)
        async with self._database.session() as session:
            free = await released_locks(session, job_id)
        for each in deliverables:
            each.locked = [lock for lock in each.locked if lock.id not in free]
        return deliverables

    async def content(
        self, job_id: str, deliverable_id: str, version: int | None = None
    ) -> DeliverableContent:
        """`None` means the current version."""
        record = await self._record(job_id, deliverable_id)
        filename, number = record.row.filename, record.version(version).number
        data = await self.data(job_id, deliverable_id, number)
        text = await asyncio.to_thread(as_text, data, filename)
        marked = text is not None and ending(filename) in MARKDOWN | {".txt"}
        return DeliverableContent(
            deliverable_id=deliverable_id,
            version=number,
            media_type=record.row.media_type,
            text=text,
            marks=await asyncio.to_thread(claim_marks, text) if text and marked else [],
            sheet=await asyncio.to_thread(previews, data, filename),
        )

    async def require(self, job_id: str, deliverable_id: str) -> None:
        """Raises `NotFound` unless the deliverable belongs to this job."""
        await self._record(job_id, deliverable_id)

    async def page(self, job_id: str, deliverable_id: str, version: int, page: int) -> str:
        """The name of a page's image in `Blobs`. Pages count from 1."""
        found = (await self._record(job_id, deliverable_id)).version(version)
        if not 1 <= page <= len(found.pages):
            raise NotFound(f"Version {version} has no rendered page {page}. {found.render_note}")
        return found.pages[page - 1]

    async def picture(self, job_id: str, deliverable_id: str, version: int, name: str) -> str:
        """The name in `Blobs` of a picture that the text shows."""
        found = (await self._record(job_id, deliverable_id)).version(version)
        if name not in found.picture_names:
            raise NotFound(f"Version {version} shows no picture “{name[:200]}”.")
        return found.pictures[found.picture_names.index(name)]

    async def data(self, job_id: str, deliverable_id: str, version: int | None = None) -> bytes:
        record = await self._record(job_id, deliverable_id)
        return await self._blobs.get(record.version(version).sha256)

    async def text(self, job_id: str, deliverable_id: str, version: int | None = None) -> str:
        """The words of any kind of file, markers included. Workbook lines read `Costs!B4: 104`."""
        record = await self._record(job_id, deliverable_id)
        stored = record.version(version).text_sha256
        return await self._blobs.get_text(stored) if stored else ""

    async def diff(self, job_id: str, deliverable_id: str, before: int, after: int) -> VersionDiff:
        """What changed in the words, sentence by sentence and word by word."""
        record = await self._record(job_id, deliverable_id)
        old, new = record.version(before), record.version(after)
        texts = [await self._all_words(each, record.row.filename) for each in (old, new)]
        note = ""
        if old.sha256 != new.sha256 and texts[0] == texts[1]:
            note = "The words are the same. What changed is something else, such as the layout."
        elif as_text(await self._blobs.get(new.sha256), record.row.filename) is None:
            note = "This compares the words. Changes of layout and pictures are not shown."
        parts = await asyncio.to_thread(compare, *texts)
        return VersionDiff(
            deliverable_id=deliverable_id, before=before, after=after, parts=parts, note=note
        )

    async def _all_words(self, version: DeliverableVersionRow, filename: str) -> str:
        """With the questions of a page for use, which its scripts write and its text leaves out."""
        text = await self._blobs.get_text(version.text_sha256) if version.text_sha256 else ""
        if ending(filename) not in (".html", ".htm"):
            return text
        page = (await self._blobs.get(version.sha256)).decode("utf-8", "replace")
        try:
            content = await asyncio.to_thread(content_of, page)
        except Invalid:
            return text
        return f"{text}\n\n{content.words}" if content else text

    async def _rename(self, record: Record, name: str) -> None:
        name = safe_filename(name)
        if name == record.row.filename:
            return
        async with self._database.session() as session:
            row = await session.get_one(DeliverableRow, record.row.id)
            row.filename = await free_name(session, row.job_id, name)
            row.media_type = media_type(name)
        record.row.filename, record.row.media_type = row.filename, row.media_type

    # --- Pages and files -------------------------------------------------------------------------

    async def render(self, deliverable_id: str, version: int) -> int:
        """Store an image of each page as the recipient would see it, and return how many."""
        return await self._pages.render(deliverable_id, version)

    async def render_waiting(self) -> int:
        """Draw new versions, and older ones that somebody wants as a PDF. For the worker."""
        return await self._pages.render_waiting()

    async def export(self, deliverable_id: str, version: int, fmt: str = "") -> ExportedFile:
        """A finished file with numbered source notes, reopened to confirm that none was lost.

        `fmt` is one of `Deliverable.formats`; empty means the first. Unless the job is complete,
        the file says so inside. A PDF needs pages, which the worker draws: until it has, this
        raises `NotReady`. Whoever can reach the sandbox calls `render` first.
        """
        loaded = await self._originals.load(deliverable_id, version)
        original = loaded.original
        known = formats_of(original.kind, original.filename)
        fmt = fmt or known[0]
        if fmt == "pdf" and fmt in known:
            return await self._export_pdf(loaded)
        file = await self._originals.export(original, fmt)
        stored = await self._blobs.put(file.data)
        return ExportedFile(file.filename, file.media_type, stored, file.notes)

    async def finished(self, deliverable_id: str, version: int, fmt: str) -> bytes:
        """The file as it will be once the job is complete, for the checks that decide on that.

        Only `export` hands files to people, so none leaves without its label.
        """
        original = (await self._originals.load(deliverable_id, version)).original
        return (await self._originals.export(replace(original, label=None), fmt)).data

    async def _export_pdf(self, loaded: Loaded) -> ExportedFile:
        original = loaded.original
        own = ending(original.filename) == ".pdf"
        pdf = Pdf(original.data, 0) if own else await self._pages.pdf(loaded)
        data = pdf.data
        if original.label:
            data = await self._originals.labelled(data, original.label)
        name = export_name(original.filename, "pdf", original.label)
        return ExportedFile(name, media_type(name), await self._blobs.put(data), pdf.notes)

    async def _record(self, job_id: str, deliverable_id: str) -> Record:
        async with self._database.session() as session:
            return await load_record(session, deliverable_id, job_id=job_id)
