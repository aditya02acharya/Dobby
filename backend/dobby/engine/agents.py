"""The agents of a job as records."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import StrandRole
from dobby.store.tables import JobRow, StrandRow, StrandStatus

from .calls import abandon
from .kit import Hold
from .news import latest_brief


async def lead_strand(hold: Hold) -> StrandRow:
    """The agent that is responsible for the job. It is one and the same through every revision."""
    head = await hold.kit.events.head()
    async with hold.write() as (session, job):
        strand = await session.scalar(
            select(StrandRow).where(StrandRow.job_id == job.id, StrandRow.role == StrandRole.LEAD)
        )
        if strand is None:
            strand = StrandRow(
                job_id=job.id,
                role=StrandRole.LEAD,
                title=job.title,
                model=job.model,
                told_seq=head,  # it is shown the state as it is, so nothing before this is news
                told_brief=await latest_brief(session, job.id),
                created_at=hold.kit.clock.now(),
            )
            session.add(strand)
            data = {"strand_id": strand.id, "role": strand.role, "title": strand.title}
            await hold.kit.events.append(session, job.id, "strand.started", data)
        strand.model = job.model  # a person may have chosen another one since
        strand.status = StrandStatus.RUNNING
        strand.finished_at = None
    return strand


async def end_strands(
    session: AsyncSession, job_id: str, status: StrandStatus, *, at: datetime, but: str = ""
) -> None:
    """Whoever is still at work stops now, except for the role `but`."""
    await session.execute(
        update(StrandRow)
        .where(
            StrandRow.job_id == job_id,
            StrandRow.status == StrandStatus.RUNNING,
            StrandRow.role != but,
        )
        .values(status=status, finished_at=at, activity="")
    )


async def set_aside(session: AsyncSession, job: JobRow, why: str, *, at: datetime) -> None:
    """Drop what the last step left unfinished, and tell the lead why."""
    await end_strands(session, job.id, StrandStatus.STOPPED, at=at, but=StrandRole.LEAD)
    lead = await session.scalar(
        select(StrandRow).where(StrandRow.job_id == job.id, StrandRow.role == StrandRole.LEAD)
    )
    if lead is not None:
        await abandon(session, lead, why, step=job.step, at=at)
