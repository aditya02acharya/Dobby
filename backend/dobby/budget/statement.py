"""What a job has spent, read from its entries."""

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CostBasis, SpendEntry, SpendSummary
from dobby.store.tables import JobBudgetRow, SpendEntryRow

_NOTHING = Decimal(0)


async def entries(session: AsyncSession, job_id: str) -> list[SpendEntry]:
    """Every call, including those that failed, oldest first."""
    query = (
        select(SpendEntryRow)
        .where(SpendEntryRow.job_id == job_id)
        .order_by(SpendEntryRow.at, SpendEntryRow.id)
    )
    return [SpendEntry.model_validate(row) for row in await session.scalars(query)]


async def summary(session: AsyncSession, job_id: str, limit: Decimal | None) -> SpendSummary:
    row = SpendEntryRow
    query = (
        select(
            row.purpose,
            func.count().label("calls"),
            func.coalesce(func.sum(row.actual_usd), 0).label("spent"),
            func.coalesce(func.sum(row.reserved_usd).filter(~row.settled), 0).label("reserved"),
            func.count().filter(row.settled, row.basis == CostBasis.UNKNOWN).label("unknown"),
            func.sum(row.input_tokens).label("input"),
            func.sum(row.cached_tokens).label("cached"),
            func.sum(row.output_tokens).label("output"),
        )
        .where(row.job_id == job_id)
        .group_by(row.purpose)
    )
    parts: Sequence = (await session.execute(query)).all()
    earlier = select(JobBudgetRow.round_from_usd).where(JobBudgetRow.job_id == job_id)
    spent = sum((part.spent for part in parts), _NOTHING)
    return SpendSummary(
        spent_usd=spent,
        round_usd=spent - (await session.scalar(earlier) or _NOTHING),
        reserved_usd=sum((part.reserved for part in parts), _NOTHING),
        limit_usd=limit,
        unknown_calls=sum(part.unknown for part in parts),
        calls=sum(part.calls for part in parts),
        input_tokens=sum(part.input for part in parts),
        cached_tokens=sum(part.cached for part in parts),
        output_tokens=sum(part.output for part in parts),
        by_purpose={part.purpose: part.spent for part in parts},
    )
