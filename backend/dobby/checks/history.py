"""What happened in a job so far, counted from its records for a decision about it."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CheckStatus, JobStatus, SpendPurpose
from dobby.store.tables import (
    EventRow,
    JobRow,
    MaterialPartRow,
    PersonRow,
    SpendEntryRow,
    StandingWorkRow,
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


async def ended_at(session: AsyncSession, job: JobRow) -> datetime | None:
    """Not `finished_at`, which is empty again as soon as somebody asks for another check."""
    return await session.scalar(
        select(func.min(EventRow.at)).where(
            EventRow.job_id == job.id,
            EventRow.type == "outcome",
            EventRow.data["round"].astext == str(job.round),
        )
    )


async def worked_by(session: AsyncSession, job: JobRow) -> frozenset[str]:
    """Also those from before a change of model."""
    used = await session.scalars(
        select(SpendEntryRow.model)
        .where(SpendEntryRow.job_id == job.id, SpendEntryRow.purpose.in_(_WORK))
        .distinct()
    )
    return frozenset([job.model, *used])
