"""What a check said last, before a change made its result stale.

The row says only that it is stale. The events have kept how it ended.
"""

from collections import defaultdict
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Check, CheckStatus
from dobby.store.tables import EventRow

_RESULTS = frozenset(
    {CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.WAIVED, CheckStatus.COULD_NOT_RUN}
)


async def with_last_results(
    session: AsyncSession, job_id: str, checks: Sequence[Check]
) -> list[Check]:
    """The same checks, each stale one with what it `was`."""
    stale = [check.id for check in checks if check.status == CheckStatus.STALE]
    if not stale:
        return list(checks)
    check_id = EventRow.data["check_id"].astext
    found = await session.execute(
        select(check_id, EventRow.data["status"].astext)
        .where(EventRow.job_id == job_id, EventRow.type == "check.finished", check_id.in_(stale))
        .order_by(EventRow.seq)
    )
    ended: dict[str, list[CheckStatus]] = defaultdict(list)
    for id_, status in found:
        if status in _RESULTS:
            ended[id_].append(CheckStatus(status))
        elif ended[id_]:  # somebody took back that they accepted it, so the one before counts
            ended[id_].pop()
    last = {id_: results[-1] for id_, results in ended.items() if results}
    return [check.model_copy(update={"was": last.get(check.id)}) for check in checks]
