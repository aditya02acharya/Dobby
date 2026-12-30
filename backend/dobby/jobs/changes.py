"""What happened in jobs since a person last looked, as results and never as activity."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Change, JobStatus, Person
from dobby.deliverables.service import AGENT
from dobby.organisation.access import visible_to
from dobby.store.tables import (
    DecisionRow,
    DeliverableRow,
    DeliverableVersionRow,
    EventRow,
    JobRow,
    MilestoneRow,
    OutcomeRow,
)

_MOST = 40


async def changes_since(session: AsyncSession, person: Person, since: datetime) -> list[Change]:
    """Newest first. A job that ended is one line, because its result covers what led to it."""
    finished = await _finished(session, person, since)
    ended = {change.job_id for change in finished}
    under_way = [
        *await _milestones(session, person, since),
        *await _versions(session, person, since),
        *await _decisions(session, person, since),
        *await _stalls(session, person, since),
    ]
    found = [*finished, *(change for change in under_way if change.job_id not in ended)]
    return sorted(found, key=lambda change: change.at, reverse=True)[:_MOST]


async def _finished(session: AsyncSession, person: Person, since: datetime) -> Sequence[Change]:
    query = (
        select(OutcomeRow, JobRow.title)
        .join(JobRow, (JobRow.id == OutcomeRow.job_id) & (JobRow.round == OutcomeRow.round))
        .where(OutcomeRow.decided_at > since, JobRow.finished_at.is_not(None), visible_to(person))
        .ext(distinct_on(OutcomeRow.job_id))
        .order_by(OutcomeRow.job_id, OutcomeRow.decided_at.desc())
    )
    return [
        Change(
            job_id=outcome.job_id,
            job_title=title,
            text=outcome.headline,
            kind="problem" if outcome.status == JobStatus.BLOCKED else "finished",
            at=outcome.decided_at,
        )
        for outcome, title in await session.execute(query)
    ]


async def _milestones(session: AsyncSession, person: Person, since: datetime) -> Sequence[Change]:
    query = (
        select(MilestoneRow, JobRow.title)
        .join(JobRow, JobRow.id == MilestoneRow.job_id)
        .where(MilestoneRow.at > since, visible_to(person))
        .order_by(MilestoneRow.at.desc())
        .limit(_MOST)
    )
    return [
        Change(job_id=row.job_id, job_title=title, text=row.text, kind="milestone", at=row.at)
        for row, title in await session.execute(query)
    ]


async def _versions(session: AsyncSession, person: Person, since: datetime) -> Sequence[Change]:
    """Only the latest version of each deliverable the agent wrote."""
    query = (
        select(DeliverableVersionRow, DeliverableRow, JobRow.title)
        .join(DeliverableRow, DeliverableRow.id == DeliverableVersionRow.deliverable_id)
        .join(JobRow, JobRow.id == DeliverableRow.job_id)
        .where(
            DeliverableVersionRow.created_at > since,
            DeliverableVersionRow.author == AGENT,
            visible_to(person),
        )
        .ext(distinct_on(DeliverableRow.id))
        .order_by(DeliverableRow.id, DeliverableVersionRow.number.desc())
    )
    return [
        Change(
            job_id=deliverable.job_id,
            job_title=title,
            text=f"{deliverable.title}, version {version.number}",
            kind="deliverable",
            at=version.created_at,
        )
        for version, deliverable, title in await session.execute(query)
    ]


async def _decisions(session: AsyncSession, person: Person, since: datetime) -> Sequence[Change]:
    query = (
        select(DecisionRow, JobRow.title)
        .join(JobRow, JobRow.id == DecisionRow.job_id)
        .where(DecisionRow.at > since, DecisionRow.by != person.name, visible_to(person))
        .order_by(DecisionRow.at.desc())
        .limit(_MOST)
    )
    return [
        Change(job_id=row.job_id, job_title=title, text=row.text, kind="decision", at=row.at)
        for row, title in await session.execute(query)
    ]


async def _stalls(session: AsyncSession, person: Person, since: datetime) -> Sequence[Change]:
    """Jobs that are getting nowhere now. One that got going again needs no mention."""
    query = (
        select(EventRow.at, JobRow)
        .join(JobRow, JobRow.id == EventRow.job_id)
        .where(
            EventRow.type == "stall.entered",
            EventRow.at > since,
            JobRow.stall.is_not(None),
            visible_to(person),
        )
        .ext(distinct_on(JobRow.id))
        .order_by(JobRow.id, EventRow.seq.desc())
    )
    return [
        Change(
            job_id=job.id,
            job_title=job.title,
            text=str((job.stall or {}).get("obstacle") or "It is finding nothing new."),
            kind="problem",
            at=at,
        )
        for at, job in await session.execute(query)
    ]
