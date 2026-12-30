"""Which sources may support a statement: all but the material that is there for something else.

One rule for `cite`, for the reviewers and for the checks. What a person changes about an item
counts at once, also for what was quoted before.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import MaterialUse
from dobby.store.tables import JobFileRow, SourceRow


async def not_quotable(session: AsyncSession, job_id: str) -> dict[str, str]:
    """The ids of sources that support nothing, each with the reason in one clause:
    "B is here for its look"."""
    rows = await session.execute(
        select(SourceRow.id, JobFileRow)
        .join(
            JobFileRow,
            (JobFileRow.file_id == SourceRow.file_id) & (JobFileRow.job_id == SourceRow.job_id),
        )
        .where(SourceRow.job_id == job_id)
    )
    return {source_id: why for source_id, row in rows if (why := why_not_quoted(row))}


def why_not_quoted(row: JobFileRow) -> str:
    """Empty when it may be."""
    if gone := why_gone(row):
        return gone
    if row.quotable:
        return ""
    if row.use == MaterialUse.LOOK:
        return f"{row.letter} is here for its look"
    return f"{row.letter} is here to be known and not quoted"


def why_gone(row: JobFileRow) -> str:
    """Empty while it is part of the material."""
    if row.removed_at is not None:
        return f"{row.letter} was taken away"
    if row.replaced_by is not None:
        return f"{row.replaced_by} is used instead of {row.letter}"
    return ""


def why_not_read(row: JobFileRow) -> str:
    """Why nobody opens it. Empty for what is only not to be quoted."""
    if row.use == MaterialUse.LOOK and not row.quotable:
        return why_not_quoted(row)
    return why_gone(row)
