"""Gaps that a person accepted, from one round to the next.

An acceptance holds for what they saw. If the check fails again later, the agent is not sent to
repair it, and the person is asked once more. Whatever a person says about a line ends it.
"""

from collections.abc import Collection

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CheckStatus
from dobby.store.tables import CheckRow


async def remember_accepted(session: AsyncSession, job_id: str, round_number: int) -> None:
    """As the next round opens."""
    accepted = select(CheckRow).where(
        CheckRow.job_id == job_id, CheckRow.status == CheckStatus.WAIVED
    )
    for check in await session.scalars(accepted):
        check.accepted_in, check.accepted_finding = round_number, check.summary


async def accept_no_longer(session: AsyncSession, clause_ids: Collection[str]) -> None:
    await session.execute(
        update(CheckRow)
        .where(CheckRow.clause_id.in_(clause_ids), CheckRow.accepted_in.is_not(None))
        .values(accepted_in=None, accepted_finding="")
    )
