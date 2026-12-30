"""What a person said about the result that a job has now."""

from sqlalchemy import ScalarSelect, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.store.tables import JobRow, OutcomeRow, VerdictRow


def latest_outcome() -> ScalarSelect[str]:
    """The id of the newest outcome, for queries on `JobRow`. A revised job has several, and a
    verdict on an earlier one says nothing about the result there is now."""
    return (
        select(OutcomeRow.id)
        .where(OutcomeRow.job_id == JobRow.id)
        .order_by(OutcomeRow.decided_at.desc(), OutcomeRow.id.desc())
        .limit(1)
        .correlate(JobRow)
        .scalar_subquery()
    )


async def result_of(
    session: AsyncSession, job_id: str
) -> tuple[OutcomeRow | None, VerdictRow | None]:
    query = (
        select(OutcomeRow, VerdictRow)
        .join(JobRow, JobRow.id == OutcomeRow.job_id)
        .outerjoin(VerdictRow, VerdictRow.outcome_id == OutcomeRow.id)
        .where(JobRow.id == job_id, OutcomeRow.id == latest_outcome())
    )
    found = (await session.execute(query)).one_or_none()
    return (found[0], found[1]) if found else (None, None)
