"""The sources of a job: numbered snapshots of what the agent opened."""

import asyncio
from collections.abc import Iterable
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import EffectiveLimits, MaterialUse, Source, SourceKind, SourceMode
from dobby.core.canonical import sha256
from dobby.core.clock import Clock
from dobby.core.domains import refusal
from dobby.core.errors import Conflict, Invalid, LimitReached, NotFound
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import FileRow, JobFileRow, JobRow, SourceRow, StrandRow

from .extraction.document import Extracted
from .extraction.extractor import Extractor
from .extraction.kinds import Given
from .extraction.plain import decode
from .fetch import Fetcher
from .fetched import FetchOutcome
from .known import Known, addresses_in, remember
from .material_rows import unpacked
from .opened import NewSource, Opened, Slice
from .outline import numbered, read_outline, span, write_outline
from .passages import Passage, cut, find, line_starts
from .projects import Project, open_project, read_member
from .quotable import why_not_read
from .window import Window

_FROM_OUTSIDE = frozenset({SourceKind.WEB, SourceKind.TOOL})
"""What a job that uses supplied documents only may not add."""
_PAGES = (".html", ".htm")
_MOST = 2_000_000  # bytes of one file in a project
_LOOKED_AT = 8_000  # bytes, to tell text from anything else
_MADE_UP = (
    "This job has read private material, and this address is not one it was given: it is not in "
    "the request, in a search result or on a page that was read. An address put together "
    "afterwards could carry private material out, so a person has to agree before it is opened."
)


class Sources:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        fetcher: Fetcher,
        extractor: Extractor,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._fetcher = fetcher
        self._extractor = extractor
        self.known = Known(database, blobs)

    # --- Adding ---------------------------------------------------------------

    async def open_web(
        self,
        job_id: str,
        url: str,
        *,
        limits: EffectiveLimits,
        agreed: bool = False,
        epoch: int | None = None,
    ) -> Opened:
        """Fetch and read a page or document. Never raises for anything the web can do.

        An address that the agent made up after the job read private material is opened only
        when a person has `agreed` to it: see `known`.
        """
        # A person is not asked about an address that the limits rule out in any case.
        may_ask = not agreed and not refusal(url, limits)
        if may_ask and await self.known.made_up_address(job_id, url):
            return Opened(None, FetchOutcome.NEEDS_A_PERSON, _MADE_UP)
        fetched = await self._fetcher.get(url, limits=limits)
        if not fetched.ok:
            return Opened(None, fetched.outcome, fetched.message)
        read = await self._extractor.extract_fetched(fetched)
        if not read.readable:
            return Opened(None, FetchOutcome.UNSUPPORTED, read.note)
        if reason := self._date_refusal(read.published_at, limits):
            return Opened(None, FetchOutcome.REFUSED_BY_LIMITS, reason)
        source, new = await self._store(
            job_id,
            NewSource(
                kind=SourceKind.WEB,
                title=read.title or fetched.final_url,
                text=read.text,
                outline=read.outline,
                author=read.author,
                publisher=read.publisher or urlsplit(fetched.final_url).hostname or "",
                published_at=read.published_at,
                version=read.version,
                url=fetched.final_url,
                sha256=sha256(fetched.data),
                private=fetched.private,
            ),
            given=[url, fetched.final_url, *(link.url for link in read.links)],
            epoch=epoch,
        )
        return Opened(source, message=self._remarks(read, limits), new=new, links=read.links)

    async def add_file(
        self,
        job_id: str,
        file_id: str,
        *,
        limits: EffectiveLimits | None = None,
        epoch: int | None = None,
    ) -> Opened:
        """Make a source of a file that belongs to the job. Only such files can be read.

        Limits on dates do not rule out what a person supplied, but the message mentions them.
        """
        async with self._database.session() as session:
            file = await session.scalar(
                select(FileRow)
                .join(JobFileRow, JobFileRow.file_id == FileRow.id)
                .where(FileRow.id == file_id, JobFileRow.job_id == job_id)
                .where(JobFileRow.removed_at.is_(None))
            )
            item = await _item(session, job_id, file_id)
        if file is None or item is None:
            raise NotFound("This job has no such file.")
        if item.use == MaterialUse.CHANGE and file.name.lower().endswith(_PAGES):
            return await self._add_page(item, file, epoch)
        if file.text_sha256 is None:
            return Opened(None, FetchOutcome.UNSUPPORTED, file.note or "This file has no text.")
        source, new = await self._store(
            job_id,
            NewSource(
                kind=SourceKind.FILE,
                title=file.title or file.name,
                text=await self._blobs.get_text(file.text_sha256),
                outline=read_outline(file.outline),
                author=file.author,
                published_at=file.published_at,
                version=file.version,
                file_id=file.id,
                sha256=file.sha256,
                private=file.private,
            ),
            epoch=epoch,
        )
        remarks = [file.note]
        if limits and Window.of(limits, self._clock.now()).is_later(file.published_at):
            remarks.append("It was published after the date this job is limited to.")
        return Opened(source, message=" ".join(filter(None, remarks)), new=new)

    async def _add_page(self, item: JobFileRow, file: FileRow, epoch: int | None) -> Opened:
        """A web page that is to be changed is code: with its tags, as it was written."""
        data = await self._blobs.get(file.sha256)
        text = decode(Given(data[:_MOST]))
        if not text.strip():
            return Opened(None, FetchOutcome.UNSUPPORTED, "This file has no text in it.")
        new = NewSource(
            kind=SourceKind.FILE, title=item.path, text=text, file_id=file.id, sha256=file.sha256,
            private=file.private,
        )  # fmt: skip
        source, is_new = await self._store(item.job_id, new, epoch=epoch)
        note = f"Only its first {_MOST:,} bytes were read." if len(data) > _MOST else ""
        return Opened(source, message=note, new=is_new)

    async def add_member(
        self, job_id: str, file_id: str, member: str, *, epoch: int | None = None
    ) -> Opened:
        """The same for one file inside a project, whose text is read from the zip. `member` is
        its path there."""
        async with self._database.session() as session:
            row = await _item(session, job_id, file_id)
            file = await session.get(FileRow, file_id)
        if row is None or file is None or row.removed_at is not None:
            raise NotFound("This job has no such file.")
        data = await asyncio.to_thread(read_member, self._blobs.path(file.sha256), member, _MOST)
        read = await self._read_member(member, data)
        if not read.readable:
            return Opened(None, FetchOutcome.UNSUPPORTED, read.note)
        source, new = await self._store(
            job_id,
            NewSource(
                kind=SourceKind.FILE,
                title=f"{unpacked(row.path)}/{member}",
                text=read.text,
                outline=read.outline,
                file_id=file.id,
                member=member,
                sha256=sha256(data),
                private=file.private,
            ),
            epoch=epoch,
        )
        note = f"Only its first {_MOST:,} bytes were read." if len(data) == _MOST else ""
        return Opened(source, message=" ".join(filter(None, [read.note, note])), new=new)

    async def _read_member(self, member: str, data: bytes) -> Extracted:
        """Code is kept as it was written, also HTML. Office files and PDFs are read as usual."""
        is_text = b"\0" not in data[:_LOOKED_AT] and not data.startswith((b"%PDF-", b"PK"))
        if not is_text:
            return await self._extractor.extract(data, name=PurePosixPath(member).name)
        text = decode(Given(data))
        if not text.strip():
            return Extracted.unreadable("This file has no text in it.")
        return Extracted(text=text)

    async def add(
        self, job_id: str, new: NewSource, *, limits: EffectiveLimits, epoch: int | None = None
    ) -> Source:
        """Store what a tool returned or a person said, so that it can be quoted.

        Returns the existing source when the job already holds the same.
        """
        if limits.source_mode == SourceMode.SUPPLIED_ONLY and new.kind in _FROM_OUTSIDE:
            raise LimitReached("This job uses supplied documents only, so this was not added.")
        if new.kind in _FROM_OUTSIDE and (reason := self._date_refusal(new.published_at, limits)):
            raise LimitReached(reason)
        if not new.text.strip():
            raise Invalid("A source needs text, and this has none.")
        source, _ = await self._store(job_id, new, epoch=epoch)
        return source

    async def mark_read(
        self,
        job_id: str,
        *,
        private: bool = False,
        untrusted: bool = False,
        given: Iterable[str] = (),
        epoch: int | None = None,
    ) -> None:
        """Remember that the job has seen such material, for things that do not become sources.

        Search results and answers of other systems are written by strangers too. `given` are the
        web addresses in it, such as those of search results.
        """
        async with self._database.session() as session:
            job = await _lock_job(session, job_id, epoch)
            _expose(job, private=private, untrusted=untrusted)
            await remember(session, job_id, given)

    # --- Reading --------------------------------------------------------------

    async def text(self, source_id: str) -> str:
        async with self._database.session() as session:
            row = await session.get(SourceRow, source_id)
        if row is None:
            raise NotFound("There is no such source.")
        return await self._blobs.get_text(row.text_sha256)

    async def read(
        self,
        job_id: str,
        number: int,
        *,
        section: str = "",
        start: int = 0,
        length: int = 12_000,
        strand_id: str | None = None,
    ) -> Slice:
        """A piece of a source: from `start`, or of the part called `section`.

        `strand_id` is the agent that reads. An assistant reads only the material it was given.
        """
        row, text = await self._load(job_id, number, strand_id)
        sections = read_outline(row.outline)
        end = len(text)
        if section:
            found = span(sections, section, len(text))
            if found is None:
                known = "; ".join(part.label for part in sections[:30]) or "none"
                raise NotFound(
                    f"Source {number} has no part called “{section}”. Its parts: {known}."
                )
            start, end = max(start, found[0]) if start < found[1] else found[0], found[1]
        elif start > 0 and start >= len(text):
            raise Invalid(f"Source {number} ends at character {len(text)}.")
        end = cut(text, start, end, max(length, 1))
        here = [part.label for part in sections if part.start <= start]
        return Slice(
            source=Source.model_validate(row),
            text=text[start:end],
            start=start,
            end=end,
            section=here[-1] if here else "",
            sections=[part.label for part in sections],
        )

    async def find(
        self,
        job_id: str,
        number: int,
        wanted: str,
        *,
        limit: int = 10,
        strand_id: str | None = None,
    ) -> list[Passage]:
        """Where the words occur. `Passage.exact` tells a match from a line that is only close."""
        row, text = await self._load(job_id, number, strand_id)
        return await asyncio.to_thread(find, text, read_outline(row.outline), wanted, limit)

    async def lines(
        self, job_id: str, number: int, first: int, last: int, *, strand_id: str | None = None
    ) -> Slice:
        """Lines `first` to `last`, counted from 1, as an error message or an editor counts them."""
        row, text = await self._load(job_id, number, strand_id)
        starts = line_starts(text)
        if first > len(starts):
            raise Invalid(f"Source {number} ends at line {len(starts)}.")
        end = starts[last] if last < len(starts) else len(text)
        start = starts[first - 1]
        return Slice(Source.model_validate(row), text[start:end], start, end, "", [])

    async def pages(
        self, job_id: str, number: int, first: int, last: int, *, strand_id: str | None = None
    ) -> Slice:
        """Pages or slides `first` to `last`, as they are numbered in the file."""
        row, text = await self._load(job_id, number, strand_id)
        places = numbered(read_outline(row.outline), len(text))
        wanted = [place for page, place in places.items() if first <= page <= last]
        if not places:
            raise Invalid(f"Source {number} has no numbered pages. Use start, or find.")
        if not wanted:
            raise Invalid(f"Source {number} has pages {min(places)} to {max(places)}.")
        start, end = wanted[0][0], wanted[-1][1]
        return Slice(Source.model_validate(row), text[start:end], start, end, "", [])

    async def line_at(self, job_id: str, number: int, start: int) -> tuple[int, int]:
        """The number of the line in which this character stands, and how many lines there are."""
        _, text = await self._load(job_id, number)
        return text.count("\n", 0, start) + 1, len(line_starts(text))

    async def project(self, sha256: str) -> Project:
        """What is in a project that was handed over as a zip."""
        return await asyncio.to_thread(open_project, self._blobs.path(sha256))

    async def _load(
        self, job_id: str, number: int, strand_id: str | None = None
    ) -> tuple[SourceRow, str]:
        async with self._database.session() as session:
            row = await session.scalar(
                select(SourceRow).where(SourceRow.job_id == job_id, SourceRow.number == number)
            )
            if row is not None and row.file_id:
                item = await _item(session, job_id, row.file_id)
                strand = await session.get(StrandRow, strand_id) if strand_id else None
                if item and (why := why_not_read(item)):
                    raise Invalid(f"{why}, so it is not read.")
                if item and strand and strand.materials and item.letter not in strand.materials:
                    raise Invalid(f"{item.letter} is not part of this assignment.")
        if row is None:
            raise NotFound(f"There is no source {number}. Use the numbers of opened sources.")
        return row, await self._blobs.get_text(row.text_sha256)

    # --- Storing ----------------------------------------------------------------

    async def _store(
        self, job_id: str, new: NewSource, *, given: Iterable[str] = (), epoch: int | None = None
    ) -> tuple[Source, bool]:
        text_sha = await self._blobs.put_text(new.text)
        if new.kind != SourceKind.TOOL:  # another system can repeat what the agent sent it
            given = [*given, *addresses_in(new.text)]
        async with self._database.session() as session:
            job = await _lock_job(session, job_id, epoch)
            _expose(job, private=new.private, untrusted=new.kind != SourceKind.PERSON)
            await remember(session, job_id, given)
            known = await session.scalar(
                select(SourceRow).where(
                    SourceRow.job_id == job_id,
                    SourceRow.text_sha256 == text_sha,
                    SourceRow.kind == new.kind,
                    _same_origin(new),
                )
            )
            if known is not None:
                known.read_again_at = self._clock.now()
                return Source.model_validate(known), False
            highest = await session.scalar(
                select(func.max(SourceRow.number)).where(SourceRow.job_id == job_id)
            )
            row = SourceRow(
                job_id=job_id,
                number=(highest or 0) + 1,
                kind=new.kind,
                title=new.title,
                author=new.author,
                publisher=new.publisher,
                published_at=new.published_at,
                version=new.version,
                url=new.url,
                asked=new.asked,
                file_id=new.file_id,
                member=new.member,
                retrieved_at=self._clock.now(),
                sha256=new.sha256 or text_sha,
                text_sha256=text_sha,
                size_chars=len(new.text),
                private=new.private,
                outline=write_outline(new.outline),
            )
            session.add(row)
            await self._events.append(
                session,
                job_id,
                "source.added",
                {
                    "source_id": row.id,
                    "number": row.number,
                    "kind": row.kind,
                    "title": row.title,
                    "url": row.url,
                },
            )
        return Source.model_validate(row), True

    def _date_refusal(self, published: datetime | None, limits: EffectiveLimits) -> str:
        window = Window.of(limits, self._clock.now())
        if window.is_later(published):
            return (
                f"This was published on {published:%d %B %Y}, after {window.before:%d %B %Y}, the "
                "date this job is limited to. It was not used."
            )
        if window.is_too_old(published):
            return (
                f"This was published on {published:%d %B %Y}. This job accepts nothing from "
                f"before {window.after:%d %B %Y}, so it was not used."
            )
        return ""

    def _remarks(self, read: Extracted, limits: EffectiveLimits) -> str:
        remarks = [read.note]
        window = Window.of(limits, self._clock.now())
        if window.is_later(read.updated_at):
            remarks.append(
                f"It was changed on {read.updated_at:%d %B %Y}, after the date this job is limited "
                "to, so parts of it may be newer. Say so if you rely on it."
            )
        if read.published_at is None and window.is_limited:
            remarks.append(
                "It states no date of publication, so whether it fits this job's limit on dates is "
                "not known. Say so if you rely on it."
            )
        return " ".join(filter(None, remarks))


def _same_origin(new: NewSource) -> ColumnElement[bool]:
    """Equal words from different places are different sources: "Access denied" says nothing.

    The same page under two addresses has one title, though. Of the material each item is a source
    of its own, because one may be quoted and another with the same words may not. And "12" from a
    tool says nothing without what the tool was asked.
    """
    if new.file_id:
        return and_(SourceRow.file_id == new.file_id, SourceRow.member == new.member)
    return and_(SourceRow.title == new.title, SourceRow.asked == new.asked)


async def _item(session: AsyncSession, job_id: str, file_id: str) -> JobFileRow | None:
    return await session.get(JobFileRow, (job_id, file_id))


async def _lock_job(session: AsyncSession, job_id: str, epoch: int | None = None) -> JobRow:
    """One at a time per job, so that numbers do not collide. Rows of the job can still be added.

    `epoch` is the caller's claim on the job. A worker that lost it writes nothing.
    """
    job = await session.scalar(
        select(JobRow).where(JobRow.id == job_id).with_for_update(key_share=True)
    )
    if job is None:
        raise NotFound("There is no such job.")
    if epoch is not None and job.epoch != epoch:
        raise Conflict("Another worker has taken this job over, so nothing was written.")
    return job


def _expose(job: JobRow, *, private: bool, untrusted: bool) -> None:
    """These only ever turn on: what has been read cannot be unread.

    Supplied files count as untrusted. The person vouches for wanting them read, not for whatever
    a supplier or applicant wrote in them.
    """
    job.read_private = job.read_private or private
    job.read_untrusted = job.read_untrusted or untrusted
