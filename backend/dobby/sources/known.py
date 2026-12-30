"""What a job was given, as opposed to what its agent put together itself.

Once a job has read private material, anything the agent composes and sends out can carry that
material with it: an address with the figures in its query, a search phrase for another system. What
the job was given cannot. An address in the request, in a search result or on a page that was read
is the same whatever the agent knows. So those go out freely, and the rest is for a person to see.

Choosing among known things still says a little. That cannot be closed here, and it is slow. What
many choices or many short pieces say together is much, so one question may have only a few.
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
    ActionRow,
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
_SHORT = 6  # characters. A page, a count, a year, a share: too little to carry anything alone
_MOST_SHORT = 40  # characters in all such pieces of one question
_MOST_PARTS = 60  # of any kind: many choices among known words, or yes and no, can spell anything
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
        words = list(_words(arguments))
        if not words:
            return []
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None or not await _has_private_from_elsewhere(session, job, system):
                return []
            declared = set(_words(schema))
            said = await _said_by_people(session, job)
            public = and_(SourceRow.kind == SourceKind.WEB, SourceRow.private.is_(False))
            readable = select(SourceRow.text_sha256).where(
                SourceRow.job_id == job_id, or_(public, _from_system(system))
            )
            text_shas = list(await session.scalars(readable))
        if sum(1 for _ in _parts(arguments)) > _MOST_PARTS:
            return list(dict.fromkeys(words))
        words = [word for word in words if word not in declared]
        short = [word for word in words if len(word) <= _SHORT]
        if sum(map(len, short)) > _MOST_SHORT:
            return list(dict.fromkeys(words))
        wanted = [
            word
            for word in dict.fromkeys(words)
            if not _is_short_number(word) and not any(word in text for text in said)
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
    """What `system` returned itself is no secret to it. Everything else that is private is.

    A run of standing work is told what the run before it found, so what those read counts too.
    """
    if not job.read_private:
        return False
    jobs = JobRow.id == job.id
    if job.standing_id is not None:
        jobs = JobRow.standing_id == job.standing_id
    sources = (
        select(SourceRow.id)
        .join(JobRow, JobRow.id == SourceRow.job_id)
        .where(jobs, SourceRow.private, ~_from_system(system))
    )
    files = (
        select(FileRow.id)
        .join(JobFileRow, JobFileRow.file_id == FileRow.id)
        .join(JobRow, JobRow.id == JobFileRow.job_id)
        .where(jobs, FileRow.private)
    )
    # The agent reads what an action was answered. The title says which system that was.
    receipts = (
        select(ActionRow.id)
        .join(JobRow, JobRow.id == ActionRow.job_id)
        .where(
            jobs,
            ActionRow.tool.in_(("mcp", "web_request")),
            ActionRow.receipt != "",
            ~ActionRow.title.endswith(f" in {system}"),
        )
    )
    for query in (sources, files, receipts):
        if await session.scalar(query.limit(1)) is not None:
            return True
    return False


async def _said_by_people(session: AsyncSession, job: JobRow) -> list[str]:
    """The request and everything people added to it. Lines of the brief that the agent worded
    are not among them, nor are passages people pointed at: the agent may have written those."""
    commands = await session.scalars(select(CommandRow.text).where(CommandRow.job_id == job.id))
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
    said = [job.request, *commands, *answers, *amended]
    return [text for text in said if text]


def _is_short_number(word: str) -> bool:
    return len(word) <= _SHORT and word.isascii() and word.lstrip("-").replace(".", "").isdigit()


def _words(value: Any) -> Iterator[str]:
    """Everything in a JSON value that can say something by itself: its texts, names and numbers.

    Just as they are sent, because spaces after a harmless word can say something too.
    """
    for part in _parts(value):
        match part:
            case Mapping():
                yield from filter(None, part)
            case str() if part:
                yield part
            case int() | float() if not isinstance(part, bool):
                yield repr(part)


def _parts(value: Any) -> Iterator[Any]:
    """A JSON value and every value inside it, however deep."""
    yield value
    if isinstance(value, Mapping):
        value = value.values()
    elif isinstance(value, str) or not isinstance(value, Sequence):
        return
    for item in value:
        yield from _parts(item)
