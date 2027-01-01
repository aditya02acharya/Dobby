"""What happened in a job so far, counted from its records for a decision about it."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CheckStatus, JobStatus, RoundStatus, SpendPurpose, StrandRole
from dobby.sources.said import is_put_together
from dobby.store.tables import (
    CheckRow,
    CommandRow,
    EventRow,
    JobRow,
    MaterialPartRow,
    OutcomeRow,
    PersonRow,
    RoundRow,
    SpendEntryRow,
    StandingWorkRow,
    StrandRow,
    ToolCallRow,
    ToolCallState,
)

_WORK = (SpendPurpose.WORK, SpendPurpose.DELEGATED)


@dataclass(frozen=True)
class Spending:
    calls_without_cost: int
    unsettled_calls: int
    unsettled_usd: Decimal


@dataclass(frozen=True, order=True)
class Part:
    """As in `material_parts`, without who read it and when."""

    file_id: str
    member: str
    start: int
    end: int
    how: str


async def parts(session: AsyncSession, job_id: str) -> Sequence[Part]:
    row = MaterialPartRow
    query = select(row.file_id, row.member, row.start, row.end, row.how).distinct()
    return sorted(Part(*each) for each in await session.execute(query.where(row.job_id == job_id)))


async def told(session: AsyncSession, standing: StandingWorkRow) -> Sequence[str]:
    """Without anybody named, whoever set it up is told (`standing.reports`)."""
    names = select(PersonRow.name).order_by(PersonRow.name)
    named = await session.scalars(names.where(PersonRow.id.in_(standing.recipients)))
    creator = names.where(PersonRow.id == standing.created_by_id)
    return named.all() or (await session.scalars(creator)).all()


async def spending(session: AsyncSession, job_id: str) -> Spending:
    unsettled = SpendEntryRow.settled.is_(False)
    without_cost = SpendEntryRow.settled & SpendEntryRow.actual_usd.is_(None)
    query = select(
        func.count().filter(without_cost),
        func.count().filter(unsettled),
        func.coalesce(func.sum(SpendEntryRow.reserved_usd).filter(unsettled), Decimal(0)),
    ).where(SpendEntryRow.job_id == job_id, or_(unsettled, without_cost))
    unknown, open_calls, held = (await session.execute(query)).one()
    return Spending(unknown, open_calls, held)


async def failed_versions(session: AsyncSession, job_id: str) -> dict[str, int]:
    """Since it was last complete: what is sent back in another round is still being repaired."""
    of_job = EventRow.job_id == job_id
    complete = select(func.max(EventRow.seq)).where(
        of_job, EventRow.type == "outcome", EventRow.data["status"].astext == JobStatus.COMPLETE
    )
    query = select(EventRow.data["versions"]).where(
        of_job,
        EventRow.type == "check.finished",
        EventRow.data["status"].astext == CheckStatus.FAILED,
        EventRow.seq > func.coalesce(complete.scalar_subquery(), 0),
    )
    first: dict[str, int] = {}
    for versions in await session.scalars(query):
        for deliverable_id, version in (versions or {}).items():
            if version:
                first[deliverable_id] = min(version, first.get(deliverable_id, version))
    return first


async def found_before(session: AsyncSession, job: JobRow) -> dict[str, str]:
    """What each check that had failed said as the round before ended, by its id."""
    row = await session.get(RoundRow, (job.id, job.round - 1))
    failed = (
        [each for each in row.checks if each.get("status") == CheckStatus.FAILED] if row else []
    )
    return {each["id"]: each.get("summary", "") for each in failed}


async def ended_at(session: AsyncSession, job: JobRow) -> datetime | None:
    """Not `finished_at`, which is empty again as soon as somebody asks for another check."""
    return await session.scalar(
        select(func.min(EventRow.at)).where(
            EventRow.job_id == job.id,
            EventRow.type == "outcome",
            EventRow.data["round"].astext == str(job.round),
        )
    )


@dataclass(frozen=True)
class Pause:
    """From the end of a round to the beginning of the next one."""

    start: datetime
    end: datetime


async def pauses(session: AsyncSession, job: JobRow) -> Sequence[Pause]:
    """Those in which something was cut short that the present result still has to answer for.

    Back to the last round that began with somebody's own words: with "Go on" nobody has said
    anything new about what was open, and a round that was set aside took nothing from it. Also back
    to the last one that ended complete, because then nothing was open.
    """
    ends = await session.execute(
        select(EventRow.data["round"].astext, EventRow.at, EventRow.data["status"].astext)
        .where(EventRow.job_id == job.id, EventRow.type == "outcome")
        .order_by(EventRow.seq.desc())
    )
    ended = {int(number): (at, status) for number, at, status in ends if number}  # the first
    opened = await session.execute(
        select(RoundRow.number, RoundRow.status, RoundRow.opened_at, CommandRow)
        .outerjoin(CommandRow, CommandRow.id == RoundRow.command_id)
        .where(RoundRow.job_id == job.id, RoundRow.number <= job.round)
        .order_by(RoundRow.number.desc())
    )
    found, since = list[Pause](), None
    for number, became, opened_at, command in opened:
        if became != RoundStatus.SET_ASIDE:
            at, status = ended.get(number, (None, ""))
            if at and since:
                found.append(Pause(at, since))
            says_nothing = command is not None and is_put_together(command)
            if status == JobStatus.COMPLETE or not says_nothing:
                break
        since = opened_at
    return found


async def worked_by(session: AsyncSession, job: JobRow) -> frozenset[str]:
    """Also those from before a change of model."""
    used = await session.scalars(
        select(SpendEntryRow.model)
        .where(SpendEntryRow.job_id == job.id, SpendEntryRow.purpose.in_(_WORK))
        .distinct()
    )
    return frozenset([job.model, *used])


@dataclass(frozen=True)
class Unreported:
    """An assistant that ended without a report of its own."""

    title: str
    stopped_by: str  # a person, or empty


async def unreported(session: AsyncSession, job: JobRow) -> Sequence[Unreported]:
    """In every round that the result comes from, until somebody has covered the part.

    One that had reported and was set to work again is not among them, and neither is one that the
    lead stopped because it had enough. One that used all of its steps is, although it ended like
    those that reported.
    """
    rounds = await _rounds_of_the_result(session, job)
    ends = await session.execute(
        select(StrandRow, EventRow.actor, EventRow.data["reported"].astext)
        .join(EventRow, EventRow.data["strand_id"].astext == StrandRow.id)
        .where(
            StrandRow.job_id == job.id,
            StrandRow.round.in_(rounds),
            EventRow.job_id == job.id,
            EventRow.type == "strand.finished",
        )
        .order_by(StrandRow.created_at, StrandRow.id, EventRow.seq)
    )
    last, reported = dict[str, tuple[StrandRow, str]](), set[str]()
    for strand, actor, has_reported in ends:
        last[strand.id] = strand, actor
        if has_reported != "false":
            reported.add(strand.id)
    everybody = [strand for strand, _ in last.values()]
    parts = {each.id: _part(each, everybody) for each in everybody}
    return [
        Unreported(strand.title, "" if actor == "engine" else actor)
        for strand, actor in last.values()
        if strand.id not in reported
        and actor != "agent"
        and not any(
            each.id in reported
            and parts[each.id] == parts[strand.id]
            and each.created_at > strand.created_at  # what came before is about something else
            for each in everybody
        )
        and not await _since_met(session, job, strand)
    ]


def _part(strand: StrandRow, everybody: Sequence[StrandRow]) -> str:
    """What it was for. The second one of the same name in a round gets a number behind it. Without
    a first one, the number is the lead's own: "Route (8)" says nothing about "Route (7)"."""
    title = strand.title.casefold()
    name = re.sub(r" \(\d+\)$", "", title)
    same_round = {each.title.casefold() for each in everybody if each.round == strand.round}
    return name if name in same_round else title


async def _rounds_of_the_result(session: AsyncSession, job: JobRow) -> list[int]:
    """Without those that were set aside, or left behind by going back to an earlier one."""
    numbers, number = list[int](), job.round
    while number:
        row = await session.get(RoundRow, (job.id, number))
        if row is None or row.status != RoundStatus.SET_ASIDE:
            numbers.append(number)
        back_to = await went_back_to(session, row) if row else None
        number = back_to.number if back_to else number - 1
    return numbers


async def _since_met(session: AsyncSession, job: JobRow, strand: StrandRow) -> bool:
    """Whether lines it was given were not met when its round ended, and all of them are now.
    Whoever judged that knew of the missing report, so the lead has made up for it by itself."""
    ended = await session.get(RoundRow, (job.id, strand.round)) if strand.lines else None
    if ended is None or strand.round == job.round:
        return False
    lines = {each["id"] for each in ended.clauses if each["number"] in strand.lines}
    before = {each["status"] for each in ended.checks if each["clause_id"] in lines}
    now = await session.scalars(
        select(CheckRow.status).where(CheckRow.job_id == job.id, CheckRow.clause_id.in_(lines))
    )
    return CheckStatus.FAILED in before and set(now) == {CheckStatus.PASSED}


async def last_said(session: AsyncSession, job: JobRow, name: str) -> str:
    """What the lead said at hand-in, in this round. When the result of an earlier round stands
    again and nobody has handed in since, what it said then."""
    row = await session.get(RoundRow, (job.id, job.round))
    if row is None:
        return await _said_in_round(session, job.id, name, job.round)
    while row is not None:
        # What a round said that was set aside is about another result.
        counts = row.status != RoundStatus.SET_ASIDE
        if counts and (said := await _said_in_round(session, job.id, name, row.number)):
            return said
        row = await went_back_to(session, row)
    return ""


async def went_back_to(session: AsyncSession, row: RoundRow) -> RoundRow | None:
    """The round whose result stands again in this one."""
    number = row.number - 1 if row.status == RoundStatus.SET_ASIDE else row.from_round
    return await session.get(RoundRow, (row.job_id, number)) if number else None


async def _said_in_round(session: AsyncSession, job_id: str, name: str, number: int) -> str:
    """An agent that hands in again after a repair often says nothing more, which does not settle
    the open points it named before."""
    text = ToolCallRow.data[name].as_string()
    of_job = OutcomeRow.job_id == job_id
    in_an_earlier_round = exists().where(
        of_job, OutcomeRow.round < number, OutcomeRow.decided_at >= ToolCallRow.finished_at
    )
    in_a_later_round = exists().where(
        of_job, OutcomeRow.round == number, OutcomeRow.decided_at < ToolCallRow.finished_at
    )
    said = await session.scalar(
        select(text)
        .join(StrandRow, StrandRow.id == ToolCallRow.strand_id)
        .where(
            ToolCallRow.job_id == job_id,
            ToolCallRow.tool == "submit",
            ToolCallRow.state == ToolCallState.DONE,
            StrandRow.role == StrandRole.LEAD,
            func.btrim(text) != "",
            ~in_an_earlier_round,
            ~in_a_later_round,
        )
        .order_by(ToolCallRow.step.desc(), ToolCallRow.id.desc())
        .limit(1)
    )
    return (said or "").strip()
