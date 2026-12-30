"""Finding past and present jobs."""

from collections.abc import Sequence

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import JobStatus, Person
from dobby.organisation.access import visible_to
from dobby.store.tables import DeliverableRow, JobRow


async def find_jobs(
    session: AsyncSession,
    person: Person,
    *,
    statuses: Sequence[JobStatus] = (),
    text: str = "",
    standing_id: str | None = None,
    before: str | None = None,
    limit: int = 50,
) -> list[JobRow]:
    """Newest first. `before` is the last job of the page before this one.

    Ids sort by creation, so a job that starts meanwhile cannot shift the pages.
    """
    query = select(JobRow).where(visible_to(person))
    if statuses:
        query = query.where(JobRow.status.in_(statuses))
    if standing_id:
        query = query.where(JobRow.standing_id == standing_id)
    if before:
        query = query.where(JobRow.id < before)
    for word in text.split():
        named = JobRow.id.in_(
            select(DeliverableRow.job_id).where(
                or_(
                    DeliverableRow.title.icontains(word, autoescape=True),
                    DeliverableRow.filename.icontains(word, autoescape=True),
                )
            )
        )
        query = query.where(
            or_(
                JobRow.title.icontains(word, autoescape=True),
                JobRow.request.icontains(word, autoescape=True),
                JobRow.headline.icontains(word, autoescape=True),
                named,
            )
        )
    return list(await session.scalars(query.order_by(JobRow.id.desc()).limit(limit)))
