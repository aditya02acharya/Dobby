"""Money by round. The counter of a job goes on through all rounds; each has the limit anew."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import RoundStatus
from dobby.store.tables import JobBudgetRow, RoundRow

type Cap = Decimal | ColumnElement[Decimal] | None


async def open_round(session: AsyncSession, job_id: str, at: datetime) -> None:
    """What was spent up to now belongs to earlier rounds. In the caller's transaction."""
    row = JobBudgetRow
    await session.execute(insert(row).values(job_id=job_id).on_conflict_do_nothing())
    await session.execute(
        update(row)
        .where(row.job_id == job_id)
        .values(round_from_usd=row.spent_usd, round_started_at=at, closing_usd=Decimal(0))
    )


def room_of_round(cap: Decimal | None, *, keeps_closing: bool) -> Cap:
    """How high the counter of a job may go in this round. `keeps_closing`: without what is kept
    for the closing steps."""
    if cap is None:
        return None
    room = JobBudgetRow.round_from_usd + cap
    return room - JobBudgetRow.closing_usd if keeps_closing else room


async def count_for_its_round(
    session: AsyncSession, job_id: str, called_at: datetime, spent: Decimal
) -> None:
    """A cost that is only known later belongs to the round in which the call was made."""
    if not spent:
        return
    await session.execute(
        update(JobBudgetRow)
        .where(JobBudgetRow.job_id == job_id, JobBudgetRow.round_started_at > called_at)
        .values(round_from_usd=JobBudgetRow.round_from_usd + spent)
    )
    its_round = select(func.max(RoundRow.number)).where(
        RoundRow.job_id == job_id, RoundRow.opened_at <= called_at
    )
    await session.execute(
        update(RoundRow)
        .where(
            RoundRow.job_id == job_id,
            RoundRow.number == its_round.scalar_subquery(),
            RoundRow.status != RoundStatus.OPEN,
        )
        .values(spent_usd=RoundRow.spent_usd + spent)
    )
