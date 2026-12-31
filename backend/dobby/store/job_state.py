"""The one way to change what a job is doing.

The record tells it by `job.status` events and time is counted by the job's clocks. Both are only
right when every change of status goes through `move`.
"""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import FINAL_STATUSES, JobStatus
from dobby.store.events import EventLog
from dobby.store.tables import JobRow

_CLOCKS = {
    JobStatus.QUEUED: "waiting",
    JobStatus.RUNNING: "working",
    JobStatus.WAITING: "waiting",
    JobStatus.PAUSED: "stopped",
}  # every other status is an outcome, and stops both

NEXT_RUN = "the next run"  # who finishes a run of standing work when the next one is due


async def move(
    session: AsyncSession,
    events: EventLog,
    job: JobRow,
    status: JobStatus,
    *,
    at: datetime,
    waiting_for: str = "",
    actor: str = "engine",
) -> None:
    """Give the job a new status, in the caller's transaction.

    `waiting_for` is "question", "approval", "limit", "day_limit" or "model". Only the gate may pass
    one of `FINAL_STATUSES`.
    """
    if job.status == status and job.waiting_for == waiting_for:
        return
    run_clock(job, _CLOCKS.get(status, "stopped"), at)
    job.status = status
    job.waiting_for = waiting_for
    job.updated_at = at
    job.wake_at = None
    if status == JobStatus.RUNNING and job.started_at is None:
        job.started_at = at
    job.finished_at = at if status in FINAL_STATUSES else None
    data = {"status": status, "waiting_for": waiting_for}
    await events.append(session, job.id, "job.status", data, actor)


def run_clock(job: JobRow, clock: str, at: datetime) -> None:
    """Add the time since the last change to the clock that was running, and start another."""
    job.working_seconds, job.waiting_seconds = elapsed(job, at)
    job.clock, job.clock_since = clock, at


def elapsed(job: JobRow, at: datetime) -> tuple[float, float]:
    """Seconds spent working and waiting so far, with the running clock counted up to `at`."""
    since = job.clock_since or at
    running = max(0.0, (at - since).total_seconds())
    return (
        job.working_seconds + (running if job.clock == "working" else 0.0),
        job.waiting_seconds + (running if job.clock == "waiting" else 0.0),
    )


def worked_in_round(job: JobRow, at: datetime) -> float:
    """What the limit for working time is about: seconds since the present round opened."""
    working, _ = elapsed(job, at)
    return working - job.round_worked_from


def is_final(job: JobRow) -> bool:
    return job.status in FINAL_STATUSES


def held_by_worker(job: JobRow, at: datetime) -> bool:
    """Whether a worker is acting on the job now, so that only it may apply an instruction."""
    return job.lease_until is not None and job.lease_until > at
