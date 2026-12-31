"""What the last run of the same standing work delivered, for the agent that does the next one.

Without it every run starts from nothing, and cannot say what has changed. The earlier result is
material like any other: it may hold words of sources, so it is marked as somebody else's, and a
job that reads it has seen what that run had seen.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import JobStatus
from dobby.store.tables import DeliverableRow, FactRow, JobRow, OutcomeRow
from dobby.tools.base import in_one_line, outside

from .kit import Hold

_DELIVERED = (JobStatus.COMPLETE, JobStatus.PARTIAL)
_MOST_GAPS = 8


async def previous_result(hold: Hold, job: JobRow) -> str:
    """ "" for a job that is no run of standing work, or the first one that delivered anything."""
    if job.standing_id is None:
        return ""
    async with hold.kit.database.session() as session:
        earlier = await _last_run(session, job)
        if earlier is None:
            return ""
        outcome = await session.scalar(
            select(OutcomeRow)
            .where(OutcomeRow.job_id == earlier.id)
            .order_by(OutcomeRow.round.desc())
            .limit(1)
        )
        facts = await session.scalars(
            select(FactRow).where(FactRow.job_id == earlier.id).order_by(FactRow.key)
        )
        lines = [_heading(earlier, outcome)]
        lines += [f"- {in_one_line(f'{fact.key}: {fact.value} {fact.unit}')}" for fact in facts]
        files = await session.execute(
            select(DeliverableRow.id, DeliverableRow.filename)
            .where(DeliverableRow.job_id == earlier.id, DeliverableRow.current_version > 0)
            .order_by(DeliverableRow.created_at, DeliverableRow.id)
        )
        delivered = files.all()
    for deliverable_id, filename in delivered:
        text = await hold.kit.deliverables.text(earlier.id, deliverable_id)
        if text.strip():
            lines.append(outside(f"the last run's {filename}", text.strip()))
    await _has_seen(hold, earlier)
    return "\n".join(lines)


async def _last_run(session: AsyncSession, job: JobRow) -> JobRow | None:
    return await session.scalar(
        select(JobRow)
        .where(
            JobRow.standing_id == job.standing_id,
            JobRow.id != job.id,
            JobRow.status.in_(_DELIVERED),
            JobRow.created_at <= job.created_at,
        )
        .order_by(JobRow.created_at.desc(), JobRow.id.desc())
        .limit(1)
    )


def _heading(earlier: JobRow, outcome: OutcomeRow | None) -> str:
    ended = earlier.finished_at or earlier.updated_at
    lines = [
        f"The last run of this standing work ended {earlier.status} on {ended:%d %B %Y}. Its "
        "result follows, so that this run can say what has changed. It was checked then and may "
        "be out of date now: look again before you repeat a statement, and cite what you open."
    ]
    if outcome is not None:
        gaps = [in_one_line(str(gap.get("finding", "")), 300) for gap in outcome.gaps[:_MOST_GAPS]]
        lines += [f"Open then: {gap}" for gap in gaps if gap]
    return "\n".join(lines)


async def _has_seen(hold: Hold, earlier: JobRow) -> None:
    async with hold.write() as (_, job):
        if earlier.read_private and not job.read_private:
            job.read_private = True
        if earlier.read_untrusted and not job.read_untrusted:
            job.read_untrusted = True
