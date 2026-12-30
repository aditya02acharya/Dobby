"""Which deliverables belong to the job as it stands.

Nothing is ever deleted from the record. When somebody goes back to an earlier round, or stops one
and keeps the result before it, the files that only later rounds had stay stored and are left out.
"""

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import NamedTuple

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import RoundStatus
from dobby.store.tables import DeliverableRow, RoundRow


class _PutBack(NamedTuple):
    versions: dict[str, int]  # {deliverable: number}, as they stood again
    at: datetime | None  # what was made after this counts too


async def present(session: AsyncSession, job_id: str) -> Sequence[DeliverableRow]:
    """Oldest first."""
    return await present_in(session, [job_id])


async def present_in(session: AsyncSession, job_ids: Collection[str]) -> list[DeliverableRow]:
    """Those of several jobs, for lists: the number of queries does not grow with them."""
    rows = await session.scalars(
        select(DeliverableRow)
        .where(DeliverableRow.job_id.in_(job_ids))
        .order_by(DeliverableRow.created_at, DeliverableRow.id)
    )
    went_back = await _went_back(session, job_ids)

    def is_present(row: DeliverableRow) -> bool:
        if (back := went_back.get(row.job_id)) is None:
            return True
        return row.id in back.versions or (back.at is not None and row.created_at > back.at)

    return [row for row in rows if is_present(row)]


async def put_back(session: AsyncSession, job_id: str) -> dict[str, int]:
    """The version of each file that stood again when somebody last went back. It carries that
    person's name and is nobody's edit: what an agent writes next starts from it."""
    went_back = (await _went_back(session, [job_id])).get(job_id)
    return went_back.versions if went_back else {}


async def _went_back(session: AsyncSession, job_ids: Collection[str]) -> dict[str, _PutBack]:
    """Of the latest round of each job in which somebody did. Not the whole row: it also holds how
    everything stood at the end, and pages ask for this every few seconds."""
    set_aside = (RoundRow.status == RoundStatus.SET_ASIDE) & RoundRow.closed_at.is_not(None)
    after = (RoundRow.versions_after, RoundRow.closed_at)
    before = (RoundRow.versions_before, RoundRow.opened_at)
    rows = await session.execute(
        select(RoundRow.job_id, set_aside, *after, *before)
        .where(RoundRow.job_id.in_(job_ids), or_(RoundRow.from_round.is_not(None), set_aside))
        .ext(distinct_on(RoundRow.job_id))
        .order_by(RoundRow.job_id, RoundRow.number.desc())
    )
    return {
        job_id: _PutBack(kept, closed) if is_aside else _PutBack(earlier, opened)
        for job_id, is_aside, kept, closed, earlier, opened in rows
    }
