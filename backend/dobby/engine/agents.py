"""The agents of a job as records."""

from sqlalchemy import select

from dobby.contract import StrandRole
from dobby.store.tables import BriefRow, StrandRow, StrandStatus

from .kit import Hold


async def lead_strand(hold: Hold) -> StrandRow:
    """The agent that is responsible for the job. It is one and the same through every revision."""
    head = await hold.kit.events.head()
    async with hold.write() as (session, job):
        strand = await session.scalar(
            select(StrandRow).where(StrandRow.job_id == job.id, StrandRow.role == StrandRole.LEAD)
        )
        if strand is None:
            known_brief = await session.scalar(
                select(BriefRow.version)
                .where(BriefRow.job_id == job.id)
                .order_by(BriefRow.version.desc())
                .limit(1)
            )
            strand = StrandRow(
                job_id=job.id,
                role=StrandRole.LEAD,
                title=job.title,
                model=job.model,
                told_seq=head,  # it is shown the state as it is, so nothing before this is news
                told_brief=known_brief or 0,
                created_at=hold.kit.clock.now(),
            )
            session.add(strand)
            data = {"strand_id": strand.id, "role": strand.role, "title": strand.title}
            await hold.kit.events.append(session, job.id, "strand.started", data)
        strand.model = job.model  # a person may have chosen another one since
        strand.status = StrandStatus.RUNNING
        strand.finished_at = None
    return strand


async def open_strands(hold: Hold) -> list[StrandRow]:
    async with hold.kit.database.session() as session:
        rows = await session.scalars(
            select(StrandRow).where(
                StrandRow.job_id == hold.job_id, StrandRow.status == StrandStatus.RUNNING
            )
        )
        return list(rows)
