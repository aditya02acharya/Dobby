"""What finished jobs have cost here, once there are enough of them to say."""

from decimal import Decimal
from math import ceil
from statistics import median

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import JobMode, JobStatus, TypicalCost
from dobby.store.tables import JobBudgetRow, JobRow

_ENOUGH = 5
_RECENT = 50
_CENT = Decimal("0.01")


async def typical_cost(session: AsyncSession) -> TypicalCost | None:
    """From the latest substantial jobs with a result. None while there are fewer than five.

    Left out are quick answers, which cost far less, and jobs with calls of unknown cost, which
    would make the figure too low.
    """
    query = (
        select(JobBudgetRow.spent_usd, JobRow.working_seconds)
        .join(JobRow, JobRow.id == JobBudgetRow.job_id)
        .where(
            JobRow.status.in_((JobStatus.COMPLETE, JobStatus.PARTIAL)),
            JobRow.mode == JobMode.SUBSTANTIAL,
            JobBudgetRow.unknown_calls == 0,
            JobBudgetRow.spent_usd > 0,
        )
        .order_by(JobRow.finished_at.desc())
        .limit(_RECENT)
    )
    jobs = (await session.execute(query)).all()
    if len(jobs) < _ENOUGH:
        return None
    costs = sorted(cost for cost, _ in jobs)
    return TypicalCost(
        jobs=len(jobs),
        median_usd=_shown(median(costs)),
        high_usd=_shown(costs[ceil(len(costs) * 0.9) - 1]),
        median_minutes=round(median(seconds for _, seconds in jobs) / 60, 1),
    )


def _shown(cost: Decimal) -> Decimal:
    """Whole cents, unless that would show a small cost as nothing."""
    return cost.quantize(_CENT if cost >= _CENT else Decimal("0.0001"))
