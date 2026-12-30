"""When the figures in an action were read: a price of last month may be wrong by now.

Only what can change counts. A file that somebody handed over says the same however often it is
read.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import EffectiveLimits, SourceKind
from dobby.evidence.records import claims_behind, load_claims
from dobby.store.tables import ActionRow, EventRow, SourceRow

_CAN_CHANGE = (SourceKind.WEB, SourceKind.TOOL)
_LOOKS_AT_THE_COPY = "read_source"  # which is no new reading
OPENS_A_PAGE = "open_page"  # the action that only reads, and may be how the figures get newer


async def read_at(session: AsyncSession, row: ActionRow) -> datetime | None:
    """The oldest reading behind the claims of the attached files, or behind those of the whole job
    when nothing is attached. None when nothing in them can go out of date."""
    if row.tool == OPENS_A_PAGE:
        return None
    claims = await load_claims(session, row.job_id)
    attached = _attached(row)
    if attached:
        used = {each.row.number for each in claims if attached & set(each.row.deliverable_ids)}
        used |= claims_behind(claims, used)
        claims = [each for each in claims if each.row.number in used]
    source_ids = {passage.source_id for each in claims for passage in each.evidence}
    if not source_ids:
        return None
    found = await session.scalars(
        select(SourceRow).where(SourceRow.job_id == row.job_id, SourceRow.kind.in_(_CAN_CHANGE))
    )
    sources = found.all()
    cited = [each for each in sources if each.id in source_ids]
    if not attached:
        # What an earlier version of a page said stays in the record for good. Nothing says that
        # the action still rests on it, so there the latest reading of the page counts.
        by_age = sorted(sources, key=lambda source: source.retrieved_at)
        latest = {_place(each): each for each in by_age}
        cited = [latest[_place(each)] for each in cited]
    first = {each.id: each.retrieved_at for each in cited}
    again = await _read_again(session, row.job_id, list(first))
    return min((max(at, again.get(each, at)) for each, at in first.items()), default=None)


async def too_old(
    session: AsyncSession, row: ActionRow, limits: EffectiveLimits, now: datetime
) -> str:
    """Why the action no longer counts when its figures are past the limit of the job."""
    days = limits.freshness_days
    read = await read_at(session, row) if days else None
    if days is None or read is None or read >= now - timedelta(days=days):
        return ""
    return (
        f"The figures in it are older than the {days} days you allow. Read the sources again and "
        "propose it anew."
    )


def _place(source: SourceRow) -> str:
    """What is the same when it is read again and says something else. Nobody noted what a tool was
    asked, so an answer of one never replaces another."""
    return source.url or source.id


def _attached(row: ActionRow) -> set[str]:
    """Ids of the deliverables that go with it."""
    notes = row.payload.get("attachments")
    if not row.attachments or not isinstance(notes, list):
        return set()
    return {str(note.get("deliverable_id")) for note in notes if isinstance(note, dict)}


async def _read_again(
    session: AsyncSession, job_id: str, source_ids: Sequence[str]
) -> dict[str, datetime]:
    """A page that still says the same stays the same source, and only the event of the call shows
    that somebody has looked."""
    if not source_ids:
        return {}
    source_id = EventRow.data["result"]["source_id"].astext
    rows = await session.execute(
        select(source_id, func.max(EventRow.at))
        .where(
            EventRow.job_id == job_id,
            EventRow.type == "tool.finished",
            EventRow.data["tool"].astext != _LOOKS_AT_THE_COPY,
            source_id.in_(source_ids),
        )
        .group_by(source_id)
    )
    return dict(rows.all())
