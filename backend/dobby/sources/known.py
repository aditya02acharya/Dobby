"""What a job was given, as opposed to what its agent put together itself.

Once a job has read private material, anything the agent composes and sends out can carry that
material with it: an address with the figures in its query, a search phrase for another system. What
the job was given cannot. An address in the request, in a search result or on a page that was read
is the same whatever the agent knows. So those go out freely, and the rest is for a person to see.

Choosing among known things still says a little. That cannot be closed here, and it is slow.
"""

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ClauseOrigin, SourceKind
from dobby.core.canonical import sha256
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import (
    ClauseRow,
    CommandRow,
    FileRow,
    JobFileRow,
    JobRow,
    KnownAddressRow,
    QuestionRow,
    SourceRow,
)

from .addresses import AddressRefused, read_target

_ADDRESS = re.compile(r"https?://[^\s<>\"'`\\^{}|\[\]]+", re.IGNORECASE)
_AFTER_AN_ADDRESS = ".,;:!?)*_"  # punctuation of the sentence around it
_MOST_REMEMBERED = 5_000  # addresses of one page or one text
_SHORT_NUMBER = 6  # characters. A page, a count, a year, a share: too little to carry anything
_ROWS_AT_ONCE = 1_000


def addresses_in(text: str) -> Iterator[str]:
    """Every web address written out in `text`."""
    for match in _ADDRESS.finditer(text):
        yield match.group().rstrip(_AFTER_AN_ADDRESS)


def digest_of(url: str) -> str | None:
    """One spelling of an address, as a digest. None for what cannot be opened anyway.

    Path and query count letter for letter: they are where composed text would travel. The part
    after `#` is never sent, so it does not count.
    """
    try:
        target = read_target(url.strip())
    except AddressRefused:
        return None
    parts = urlsplit(url.strip())
    query = f"?{parts.query}" if parts.query else ""
    spelling = f"{target.scheme}://{target.host}:{target.port}{parts.path or '/'}{query}"
    return sha256(spelling.encode())


async def remember(session: AsyncSession, job_id: str, addresses: Iterable[str]) -> None:
    """Note that the job was given these addresses. Inside the caller's transaction."""
    digests = {digest for url in addresses if (digest := digest_of(url))}
    rows = [{"job_id": job_id, "digest": digest} for digest in sorted(digests)[:_MOST_REMEMBERED]]
    for start in range(0, len(rows), _ROWS_AT_ONCE):
        chunk = rows[start : start + _ROWS_AT_ONCE]
        await session.execute(insert(KnownAddressRow).values(chunk).on_conflict_do_nothing())


class Known:
    def __init__(self, database: Database, blobs: Blobs) -> None:
        self._database = database
        self._blobs = blobs

    async def made_up_address(self, job_id: str, url: str) -> bool:
        """Whether opening `url` could carry private material out: the job has read some, and
        nothing it was given names this address."""
        digest = digest_of(url)
        if digest is None:
            return False  # it will not be opened at all
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None or not job.read_private:
                return False
            if await session.get(KnownAddressRow, (job_id, digest)) is not None:
                return False
            said = await _said_by_people(session, job)
        return all(digest_of(address) != digest for text in said for address in addresses_in(text))

    async def made_up_words(
        self, job_id: str, arguments: Mapping[str, Any], *, system: str, schema: Mapping[str, Any]
    ) -> list[str]:
        """The parts of `arguments` for the tool of another `system` that could carry private
        material to it. Empty when the job has read none from elsewhere, or when every word is one
        that people said, that a public page says, or that this system wrote itself."""
        wanted = list(dict.fromkeys(_words(arguments)))
        if not wanted:
            return []
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None or not await _has_private_from_elsewhere(session, job, system):
                return []
            declared = set(_words(schema))
            said = await _said_by_people(session, job)
            readable = select(SourceRow.text_sha256).where(
                SourceRow.job_id == job_id,
                or_(SourceRow.kind == SourceKind.WEB, _from_system(system)),
            )
            text_shas = list(await session.scalars(readable))
        wanted = [
            word
            for word in wanted
            if word not in declared and not any(word in text for text in said)
        ]
        for text_sha in text_shas:
            if not wanted:
                break
            text = await self._blobs.get_text(text_sha)
            wanted = [word for word in wanted if word not in text]
        return wanted


def _from_system(system: str) -> ColumnElement[bool]:
    return and_(SourceRow.kind == SourceKind.TOOL, SourceRow.publisher == system)


async def _has_private_from_elsewhere(session: AsyncSession, job: JobRow, system: str) -> bool:
    """What `system` returned itself is no secret to it. Everything else that is private is."""
    if not job.read_private:
        return False
    sources = select(SourceRow.id).where(
        SourceRow.job_id == job.id, SourceRow.private, ~_from_system(system)
    )
    files = (
        select(FileRow.id)
        .join(JobFileRow, JobFileRow.file_id == FileRow.id)
        .where(JobFileRow.job_id == job.id, FileRow.private)
    )
    return (
        await session.scalar(sources.limit(1)) is not None
        or await session.scalar(files.limit(1)) is not None
    )


async def _said_by_people(session: AsyncSession, job: JobRow) -> list[str]:
    """The request and everything people added to it. Lines of the brief that the agent worded
    are not among them."""
    commands = await session.execute(
        select(CommandRow.text, CommandRow.passage).where(CommandRow.job_id == job.id)
    )
    answers = await session.scalars(
        select(QuestionRow.answer).where(
            QuestionRow.job_id == job.id, QuestionRow.answer.is_not(None)
        )
    )
    amended = await session.scalars(
        select(ClauseRow.text).where(
            ClauseRow.job_id == job.id, ClauseRow.origin == ClauseOrigin.AMENDED
        )
    )
    said = [job.request, *(part for row in commands for part in row), *answers, *amended]
    return [text for text in said if text]


def _words(value: Any) -> Iterator[str]:
    """Everything in a JSON value that can say something: its texts, its names, its long numbers."""
    match value:
        case str():
            if value.strip():
                yield value.strip()
        case bool() | None:
            return
        case int() | float():
            if len(repr(value)) > _SHORT_NUMBER:
                yield repr(value)
        case Mapping():
            for key, item in value.items():
                yield from _words(key)
                yield from _words(item)
        case Sequence():
            for item in value:
                yield from _words(item)
