"""Choosing what to remember for one job, in a way that can be explained in a sentence.

A memory says when it applies: kinds of deliverable and subject words, separated by commas. It is
used when one of these is a kind the job delivers, or when all of its words are in the request.
Nothing, or a word such as "always", means every job. No model is asked, so the same job always
gets the same advice.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import DeliverableKind, JobStatus, MemoryKind, MemoryStatus
from dobby.core.clock import Clock
from dobby.core.errors import NotFound
from dobby.prompts.registry import Prompts
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import (
    DeliverableRow,
    JobRow,
    MemoryRow,
    MemoryUseRow,
    MemoryVersionRow,
)

from .guard import overreach
from .judged import result_of
from .memories import Memories

MOST = 8  # memories for one job; more would crowd out the job itself
_ALWAYS = frozenset({"all", "always", "any", "anything", "every job", "all jobs", "everything"})

_KIND_WORDS: dict[DeliverableKind, tuple[str, ...]] = {
    DeliverableKind.ANSWER: ("question", "research"),
    DeliverableKind.DOCUMENT: ("report", "memo", "letter", "writing"),
    DeliverableKind.SLIDES: ("presentation", "deck"),
    DeliverableKind.SPREADSHEET: ("workbook", "forecast", "model"),
    DeliverableKind.ANALYSIS: ("data analysis", "dashboard"),
    DeliverableKind.SOFTWARE: ("code", "script", "website"),
    DeliverableKind.PROCESS: ("email", "message"),
    DeliverableKind.DESIGN: ("image", "layout"),
    DeliverableKind.EXPERIMENT: ("simulation",),
    DeliverableKind.MONITORING: ("watching", "alert"),
    DeliverableKind.INTERACTIVE: ("lesson", "quiz", "calculator"),
}


@dataclass(frozen=True)
class Match:
    memory: MemoryRow
    reason: str  # for people: 'the job delivers a spreadsheet'
    strength: int


def match(memory: MemoryRow, request: str, kinds: Iterable[DeliverableKind]) -> Match | None:
    # A term without a letter or a digit says nothing, and would fit every request.
    terms = [term.strip() for term in memory.applies_to.split(",") if re.search(r"\w", term)]
    if not terms or not _ALWAYS.isdisjoint(term.casefold() for term in terms):
        return Match(memory, "it applies to every job", 0)
    kind_words = {_stem(word): kind for kind in kinds for word in (kind.value, *_KIND_WORDS[kind])}
    in_request = {_stem(word) for word in re.findall(r"\w+", request)}
    reasons = []
    for term in terms:
        if kind := kind_words.get(_stem(term)):
            reasons.append(f"the job delivers: {kind.value}")
        elif all(_stem(word) in in_request for word in re.findall(r"\w+", term)):
            reasons.append(f'the request mentions "{term}"')
    return Match(memory, "; ".join(dict.fromkeys(reasons)), len(reasons)) if reasons else None


def choose(
    memories: Sequence[MemoryRow], request: str, kinds: Sequence[DeliverableKind]
) -> list[Match]:
    """Preferences first, because a person asked for them; then the closest and the newest."""
    found = [hit for memory in memories if (hit := match(memory, request, kinds))]
    found.sort(key=lambda hit: hit.memory.id, reverse=True)
    found.sort(key=lambda hit: (hit.memory.kind == MemoryKind.METHOD, -hit.strength))
    return found[:MOST]


class Recall:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        memories: Memories,
        prompts: Prompts,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._memories = memories
        self._prompts = prompts

    async def preferences(self, job_id: str) -> str:
        """What is known about the person, for triage. One line each, and empty if nothing is."""
        in_use = await self._in_use()
        async with self._database.session() as session:
            job = await _job(session, job_id)
            rows = await _of_person(session, job, in_use)
        about_person = [row for row in rows if row.kind != MemoryKind.METHOD]
        # The kinds are not known yet, so nothing is left out because of its kind.
        return _lines(
            hit.memory for hit in choose(about_person, job.request, list(DeliverableKind))
        )

    async def advise(self, job_id: str) -> str:
        """The memories that fit this job, worded as advice. Empty when there are none.

        The first call that finds some records them. Later calls return the same words, so that the
        beginning of the context stays the same, less what was deleted, retired or has expired.
        """
        in_use = await self._in_use()
        async with self._database.session() as session:
            job = await _job(session, job_id)
            chosen_before = select(MemoryUseRow.memory_id).where(MemoryUseRow.job_id == job_id)
            if await session.scalar(chosen_before.limit(1)) is None:
                kinds = await session.scalars(
                    select(DeliverableRow.kind).where(DeliverableRow.job_id == job_id).distinct()
                )
                memories = await _of_person(session, job, in_use)
                chosen = choose(memories, f"{job.title} {job.request}", sorted(kinds))
                await self._record(session, job_id, chosen)
            given = await _given(session, job_id, in_use)
        lines = _lines(given)
        return self._prompts.render("advice", lessons=lines).text if lines else ""

    async def settle(self, session: AsyncSession, job: JobRow) -> None:
        """Note whether the jobs that used a memory turned out right.

        A person's verdict counts most, then the completion gate. It shows what went together, not
        what caused it: only a trial compares.
        """
        outcome, verdict = await result_of(session, job.id)
        helped = None
        if outcome is not None and outcome.status != JobStatus.CANCELLED:
            judged_right = verdict is None or verdict.correct
            helped = outcome.status == JobStatus.COMPLETE and judged_right
        await session.execute(
            update(MemoryUseRow).where(MemoryUseRow.job_id == job.id).values(helped=helped)
        )

    async def _in_use(self) -> ColumnElement[bool]:
        return (await self._memories.still_kept()) & (MemoryRow.status == MemoryStatus.ACTIVE)

    async def _record(self, session: AsyncSession, job_id: str, chosen: list[Match]) -> None:
        if not chosen:
            return
        at = self._clock.now()
        rows = [
            {"memory_id": hit.memory.id, "job_id": job_id, "version": hit.memory.version, "at": at}
            for hit in chosen
        ]
        await session.execute(insert(MemoryUseRow).values(rows).on_conflict_do_nothing())
        why = [{"id": hit.memory.id, "because": hit.reason} for hit in chosen]
        await self._events.append(session, job_id, "memory.changed", {"used": why})


def _lines(memories: Iterable[MemoryRow | MemoryVersionRow]) -> str:
    # A memory that was stored before a rule existed is held back here.
    return "\n".join(f"- {memory.text}" for memory in memories if not overreach(memory.text))


async def _job(session: AsyncSession, job_id: str) -> JobRow:
    job = await session.get(JobRow, job_id)
    if job is None:
        raise NotFound("There is no such job.")
    return job


async def _of_person(
    session: AsyncSession, job: JobRow, in_use: ColumnElement[bool]
) -> list[MemoryRow]:
    """Methods, and what belongs to the person who asked. Nobody else's preferences."""
    shared = MemoryRow.person_id.is_(None)
    own = (
        shared
        if job.requested_by_id is None
        else shared | (MemoryRow.person_id == job.requested_by_id)
    )
    return list((await session.scalars(select(MemoryRow).where(in_use, own))).all())


async def _given(
    session: AsyncSession, job_id: str, in_use: ColumnElement[bool]
) -> list[MemoryVersionRow]:
    """In the wording it had when the job was given it."""
    query = (
        select(MemoryVersionRow)
        .join(
            MemoryUseRow,
            (MemoryUseRow.memory_id == MemoryVersionRow.memory_id)
            & (MemoryUseRow.version == MemoryVersionRow.version),
        )
        .join(MemoryRow, MemoryRow.id == MemoryUseRow.memory_id)
        .where(MemoryUseRow.job_id == job_id, in_use)
        .order_by(MemoryUseRow.memory_id)
    )
    return list((await session.scalars(query)).all())


def _stem(word: str) -> str:
    return word.casefold().removesuffix("s")
