"""Which sources may support a statement: all but the material that is there for something else.

One rule for `cite`, for the reviewers and for the checks. What a person changes about an item
counts at once, also for what was quoted before.
"""

import re
from collections.abc import Sequence

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import MaterialUse
from dobby.store.tables import JobFileRow, SourceRow, ToolCallRow

_REPEATING = ("recall", "keep_in_view")  # tools that show what other results showed
_REPEATED = re.compile(r'<outside from="(r\d+|source \d+)"')  # as those mark each of them


async def not_quotable(session: AsyncSession, job_id: str) -> dict[str, str]:
    """The ids of sources that support nothing, each with the reason in one clause:
    "B is here for its look"."""
    rows = await _with_their_items(session, job_id)
    return {source.id: why for source, row in rows if (why := why_not_quoted(row))}


async def _with_their_items(
    session: AsyncSession, job_id: str
) -> Sequence[tuple[SourceRow, JobFileRow]]:
    rows = await session.execute(
        select(SourceRow, JobFileRow)
        .join(
            JobFileRow,
            (JobFileRow.file_id == SourceRow.file_id) & (JobFileRow.job_id == SourceRow.job_id),
        )
        .where(SourceRow.job_id == job_id)
    )
    return [(source, row) for source, row in rows]


async def withdrawn(session: AsyncSession, job_id: str) -> dict[str, str]:
    """What nobody opens again, by its number, such as "source 7" or "r41": sources of an item that
    is not read any more, and results that showed one or repeated such a result. Each with the
    reason. What a program printed is not among them, because nothing says what it read."""
    files = {
        row.file_id: why
        for row in await session.scalars(select(JobFileRow).where(JobFileRow.job_id == job_id))
        if (why := why_not_read(row))
    }
    if not files:
        return {}
    sources = {
        source.id: (f"source {source.number}", why)
        for source, row in await _with_their_items(session, job_id)
        if (why := why_not_read(row))
    }
    found = dict(sources.values())
    data = ToolCallRow.data
    again = ToolCallRow.tool.in_(_REPEATING)
    calls = await session.execute(
        select(
            ToolCallRow.number,
            data["source"].as_string(),
            data["shown"],
            data["looked"]["file_id"].as_string(),
            data["id"].as_string(),
            case((again, ToolCallRow.result), else_=""),
        )
        .where(ToolCallRow.job_id == job_id)
        .order_by(ToolCallRow.number)
    )
    for number, source, shown, looked, opened, repeated in calls:
        refs = [f"source {source}", opened, *_REPEATED.findall(repeated)]
        refs += [
            sources[each["source_id"]][0] for each in shown or [] if each["source_id"] in sources
        ]
        if why := next((found[ref] for ref in refs if ref in found), files.get(looked)):
            found[f"r{number}"] = why
    return found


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
