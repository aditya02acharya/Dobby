"""Holding a job to its working time and deadline, and saying early that they may not suffice."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import EffectiveLimits, JobStatus, Phase
from dobby.jobs.state import elapsed, move
from dobby.store.tables import DecisionRow, JobRow

from .agents import set_aside
from .forecast import TimeLeft, time_left, unlikely_to_fit
from .kit import MAX_REPAIRS, Hold

_TIME_USED_UP = (
    "The permitted working time is used up. Allow more, or finish with what there is now."
)
_DEADLINE_PASSED = "The deadline has passed, so what exists is checked and delivered."


type StillBlocked = Callable[[AsyncSession], Awaitable[bool]]


async def wait_for_person(
    hold: Hold,
    waiting_for: str,
    activity: str,
    still_blocked: StillBlocked | None = None,
    *,
    until: datetime | None = None,
) -> bool:
    """Stop until somebody decides, or until `until` when the reason then ends by itself. A
    deadline ends the wait, because a result then is worth more than an answer.

    `still_blocked` looks again while the job is locked, because an answer that came just before
    would not wake it. Returns False when the job goes on after all.
    """
    limits = await hold.kit.policy.effective(hold.job_id)
    async with hold.write() as (session, job):
        if still_blocked is not None and not await still_blocked(session):
            return False
        now = hold.kit.clock.now()
        job.activity = activity
        await move(
            session, hold.kit.events, job, JobStatus.WAITING, at=now, waiting_for=waiting_for
        )
        ends = [at for at in (limits.deadline_at, until) if at is not None and at > now]
        job.wake_at = min(ends, default=None)
    return True


async def time_allows(hold: Hold, job: JobRow) -> bool:
    """False when the work has to end here: for the checks, or until a person allows more."""
    limits = await hold.kit.policy.effective(job.id)
    now = hold.kit.clock.now()
    worked, _ = elapsed(job, now)
    left = time_left(limits, worked, now)
    await _warn(hold, job, left, worked, limits)
    if left.deadline is not None and left.deadline <= 0:
        async with hold.write() as (session, row):
            row.repairs = MAX_REPAIRS
            await set_aside(session, row, _DEADLINE_PASSED, at=now)
            text = _DEADLINE_PASSED
            session.add(DecisionRow(job_id=job.id, text=text, rationale="", by="engine", at=now))
            await hold.kit.events.append(session, job.id, "decision", {"text": text})
            await hold.enter(session, row, Phase.CHECK)
        return False
    if left.working is not None and left.working <= 0:
        await wait_for_person(hold, "limit", _TIME_USED_UP)
        return False
    return True


async def _warn(
    hold: Hold, job: JobRow, left: TimeLeft, worked: float, limits: EffectiveLimits
) -> None:
    if limits.working_minutes is None and limits.deadline_at is None and not job.unlikely_to_fit:
        return
    drafts = await hold.kit.deliverables.of_job(job.id)
    has_draft = any(each.current_version for each in drafts)
    warning = unlikely_to_fit(left, job.phase, worked, has_draft=has_draft)
    if bool(warning) == bool(job.unlikely_to_fit) and not left.over:
        return  # the minutes in it change all the time, and the interface shows them itself
    async with hold.write() as (session, row):
        row.unlikely_to_fit = warning
        row.updated_at = hold.kit.clock.now()
        if warning:
            await hold.kit.events.append(session, job.id, "notice", {"text": warning})
