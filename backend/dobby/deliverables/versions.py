"""Stores versions: merges what two sides wrote, keeps settled wording, and never overwrites."""

import asyncio
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import DeliverableVersion
from dobby.core.canonical import sha256
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid
from dobby.evidence.marks import MARKER
from dobby.sources.extraction.extractor import Extractor
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import DeliverableVersionRow, LockedPassageRow

from .exports.markup import pictures as shown_pictures
from .facts import leave_behind, link_claims, link_new_version
from .formats import MARKDOWN, ending
from .intake import Draft
from .locks import new_locks, outdated_locks, released_locks, require_locked
from .page_sources import claims_in
from .passages import changes, merge
from .present import put_back
from .records import Record, load_record, lock_job
from .words import as_text, words_of

AGENT = "agent"
_ATTEMPTS = 5  # when somebody else stores a version at the same moment


@dataclass(frozen=True)
class Writing:
    """A version that somebody wants to store."""

    author: str
    note: str
    base_version: int | None
    draft: Draft
    lock_changes: bool = False

    @property
    def by_agent(self) -> bool:
        return self.author == AGENT


@dataclass(frozen=True)
class _Prepared:
    """The same, after it was merged and checked against the version that is current."""

    after: int  # the version it follows
    data: bytes
    text: str
    note: str
    pictures: dict[str, bytes]
    locks: list[LockedPassageRow] = field(default_factory=list)
    released: list[str] = field(default_factory=list)  # ids of locks that no longer hold


class Versions:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        extractor: Extractor,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._extractor = extractor

    async def write(self, record: Record, writing: Writing) -> DeliverableVersion:
        """Prepare outside of any transaction, then store, unless somebody was quicker."""
        for _ in range(_ATTEMPTS):
            current = record.current
            if current and current.sha256 == sha256(writing.draft.data):
                await self._confirm(record, current)
                return DeliverableVersion.model_validate(current)
            version = await self._prepared(record, writing)
            stored = await self._store(record, writing, version)
            if stored is not None:
                return DeliverableVersion.model_validate(stored)
            record = await self.reload(record)
        raise Conflict(f"{record.row.filename} is being changed by somebody else. Try again.")

    async def _confirm(self, record: Record, current: DeliverableVersionRow) -> None:
        """Made again, it came out the same: it is not behind another file any more."""
        if not record.row.stale_reason:
            return
        text = await self._blobs.get_text(current.text_sha256) if current.text_sha256 else ""
        async with self._database.session() as session:
            await lock_job(session, record.row.job_id)
            fresh = await load_record(session, record.row.id, lock=True)
            if fresh.row.current_version == current.number:
                await link_new_version(session, fresh.row, text)

    async def _prepared(self, record: Record, writing: Writing) -> _Prepared:
        filename, data, note = record.row.filename, writing.draft.data, writing.note
        current = record.current
        pictures = dict(writing.draft.pictures)
        locks: list[LockedPassageRow] = []
        released: list[str] = []
        if current and (merged := await self._merged(record, writing)):
            data, remark = merged
            note = " ".join(filter(None, [note, remark]))
            wanted = shown_pictures(data.decode()) if ending(filename) in MARKDOWN else []
            known = await self.pictures(record) | pictures
            pictures = {name: known[name] for name in wanted if name in known}
        text = await words_of(data, filename, self._extractor)
        if ending(filename) == ".pdf" and MARKER.search(text):
            raise Invalid(
                "A PDF cannot hold numbered source notes. Write the text with write_deliverable "
                "and leave the markers in: it can be downloaded as Word and as PDF, with notes."
            )
        if writing.by_agent:
            async with self._database.session() as session:
                free = await released_locks(session, record.row.job_id)
            binding = [lock for lock in record.locks if lock.id not in free]
            if text or not binding:
                require_locked(text, binding, filename)
            freed = [lock for lock in record.locks if lock.id in free]
            released = [lock.id for lock in outdated_locks(text, freed)]
        elif current:
            old = await self._blobs.get_text(current.text_sha256) if current.text_sha256 else ""
            gone = outdated_locks(text, record.locks)
            released = [lock.id for lock in gone]
            kept = [lock for lock in record.locks if lock not in gone]
            if writing.lock_changes:
                changed = await asyncio.to_thread(changes, old, text)
                made = (record.row.id, changed, kept, writing.author, writing.note)
                locks = new_locks(*made, self._clock.now())
        after = record.row.current_version
        return _Prepared(after, data, text, note, pictures, locks, released)

    async def _merged(self, record: Record, writing: Writing) -> tuple[bytes, str] | None:
        """The new text with what others stored since its base, and a remark about it."""
        base = next((v for v in record.versions if v.number == writing.base_version), None)
        current = record.version()
        if base is not None and writing.by_agent:
            async with self._database.session() as session:
                stood_again = (await put_back(session, record.row.job_id)).get(record.row.id, 0)
            base = next((v for v in record.versions if v.number == stood_again > base.number), base)
        if base is None and writing.base_version is not None:
            raise Invalid(f"{record.row.filename} has no version {writing.base_version}.")
        if base is None or base.number == current.number:
            return None
        # A person may write from two windows, so their own later version counts as another's.
        # The agent's later versions are its own steps, and what it writes now replaces them.
        others = [
            v
            for v in record.versions
            if v.number > base.number and not (writing.by_agent and v.author == AGENT)
        ]
        if not others:
            return None
        filename = record.row.filename
        old, now = [
            as_text(await self._blobs.get(each.sha256), filename) for each in (base, current)
        ]
        new = as_text(writing.draft.data, filename)
        if old is None or now is None or new is None:
            raise Conflict(
                f"{others[-1].author} stored version {current.number} of {filename} meanwhile. "
                "Start from that version."
            )
        if writing.by_agent:
            result = await asyncio.to_thread(merge, old, now, new)
            return result.text.encode(), f"Keeps the changes {others[-1].author} made meanwhile."
        result = await asyncio.to_thread(merge, old, new, now)
        people = [each.author for each in others if each.author != AGENT]
        if people and result.given_up:
            who = "You" if people[-1] == writing.author else people[-1]
            raise Conflict(
                f"{who} changed the same sentences meanwhile. Copy your text, load the "
                f"page again, and put your changes into version {current.number}."
            )
        remark = f"Merged with version {current.number}."
        if result.given_up:
            remark += f" Your wording replaced the agent's in {len(result.given_up)} places."
        return result.text.encode(), remark

    async def _store(
        self, record: Record, writing: Writing, version: _Prepared
    ) -> DeliverableVersionRow | None:
        """None when another version was stored since `record` was read."""
        sha = await self._blobs.put(version.data)
        text_sha = await self._blobs.put_text(version.text) if version.text else None
        pictures = {name: await self._blobs.put(data) for name, data in version.pictures.items()}
        async with self._database.session() as session:
            await lock_job(session, record.row.job_id)
            fresh = await load_record(session, record.row.id, lock=True)
            known = {lock.id for lock in record.locks}
            if (
                fresh.row.current_version != version.after
                or {lock.id for lock in fresh.locks} != known
            ):
                return None
            row = DeliverableVersionRow(
                deliverable_id=fresh.row.id,
                # Not always the next one: going back to a round before the file was written
                # leaves the job without a current version, and the versions stay.
                number=max((each.number for each in fresh.versions), default=0) + 1,
                author=writing.author,
                note=version.note,
                base_version=writing.base_version,
                size_bytes=len(version.data),
                sha256=sha,
                text_sha256=text_sha,
                picture_names=list(pictures),
                pictures=list(pictures.values()),
                created_at=self._clock.now(),
            )
            session.add(row)
            session.add_all(version.locks)
            for lock in fresh.locks:
                if lock.id in version.released:
                    await session.delete(lock)
            fresh.row.current_version = row.number
            # A file that was behind catches up. A PDF is made from the others and never leads.
            leads = not fresh.row.stale_reason and ending(fresh.row.filename) != ".pdf"
            await link_new_version(session, fresh.row, version.text)
            if leads:
                await leave_behind(session, fresh.row)
            named = claims_in(fresh.row.filename, version.data, version.text)
            await link_claims(session, fresh.row, named)
            await self.announce(session, fresh, version.note, writing.author)
        return row

    async def announce(self, session: AsyncSession, record: Record, note: str, author: str) -> None:
        row = record.row
        data = {
            "deliverable_id": row.id,
            "title": row.title,
            "filename": row.filename,
            "version": row.current_version,
            "author": author,
            "note": note,
        }
        await self._events.append(session, row.job_id, "deliverable.version", data, author)

    async def announce_passages(
        self, session: AsyncSession, record: Record, note: str, author: str
    ) -> None:
        """What has to stay as it is changed, and the file did not."""
        data = {"deliverable_id": record.row.id, "title": record.row.title, "note": note}
        await self._events.append(session, record.row.job_id, "deliverable.passages", data, author)

    async def pictures(self, record: Record) -> dict[str, bytes]:
        current = record.current
        if current is None:
            return {}
        named = zip(current.picture_names, current.pictures, strict=True)
        return {name: await self._blobs.get(sha) for name, sha in named}

    async def reload(self, record: Record) -> Record:
        async with self._database.session() as session:
            return await load_record(session, record.row.id)
