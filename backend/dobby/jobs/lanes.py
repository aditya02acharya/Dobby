"""A job's history as stretches of one state, read from recorded events and never estimated."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import JobStatus, LaneSegment, LaneState
from dobby.store.tables import EventRow

_STATES = {
    JobStatus.RUNNING: LaneState.WORKING,
    JobStatus.WAITING: LaneState.WAITING,
    JobStatus.PAUSED: LaneState.PAUSED,
}  # in the queue, nobody works on the job and it waits for nobody: a gap
_TYPES = ("job.status", "stall.entered", "stall.left")


async def lanes(session: AsyncSession, job_ids: Sequence[str]) -> dict[str, list[LaneSegment]]:
    """For every job at once. One that has not started yet has an empty lane."""
    query = (
        select(EventRow)
        .where(EventRow.job_id.in_(job_ids), EventRow.type.in_(_TYPES))
        .order_by(EventRow.seq)
    )
    histories: dict[str, list[EventRow]] = defaultdict(list)
    for event in await session.scalars(query):
        histories[event.job_id or ""].append(event)
    return {job_id: segments(histories[job_id]) for job_id in job_ids}


def segments(history: Iterable[EventRow]) -> list[LaneSegment]:
    found: list[LaneSegment] = []
    status, stalled = None, False
    for event in history:
        match event.type:
            case "stall.entered":
                stalled = True
            case "stall.left":
                stalled = False
            case _:
                status = JobStatus(event.data["status"])
        state = _STATES.get(status) if status else None
        if state == LaneState.WORKING and stalled:
            state = LaneState.NOTHING_NEW
        _continue(found, state, event.at)
    return found


def _continue(found: list[LaneSegment], state: LaneState | None, at: datetime) -> None:
    current = found[-1] if found and found[-1].end is None else None
    if current is not None:
        if current.state == state:
            return
        current.end = at
        if current.end <= current.start:
            found.pop()  # it lasted no time at all
    if state is not None:
        found.append(LaneSegment(state=state, start=at))
