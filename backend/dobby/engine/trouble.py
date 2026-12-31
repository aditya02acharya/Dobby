"""What an error means for a job: wait and try again, ask a person, or stop."""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dobby.budget.errors import BudgetExceeded
from dobby.contract import JobStatus
from dobby.core.errors import DobbyError, Unavailable
from dobby.gateway.errors import ModelInterrupted, ModelUnavailable
from dobby.sandbox.errors import SandboxUnavailable
from dobby.store.job_state import move
from dobby.store.session import DATABASE_AWAY
from dobby.store.tables import JobRow

from .forecast import in_words, next_day
from .kit import NEEDS_ANOTHER_MODEL, DatabaseGone, Hold, Suspended
from .timekeeping import wait_for_person
from .view import ContextTooSmall

log = logging.getLogger(__name__)

_FIRST_WAIT = 30.0  # seconds
_LONGEST_WAIT = 900.0
_ATTEMPTS = 3


async def handle(hold: Hold, error: Exception) -> None:
    """Leave the job in a state from which it goes on by itself or after a person's word."""
    if isinstance(error, ExceptionGroup):
        error = error.exceptions[0]
    if isinstance(error, Suspended):
        error = error.cause
    if isinstance(error, DATABASE_AWAY):
        gone = DatabaseGone()
        gone.__cause__ = error  # for the log
        error = gone
    match error:
        case BudgetExceeded(scope="day"):
            # Raising the job's own budget would not help, so this is a wait of its own kind. It
            # ends when the day does, or when an owner raises the limit for all jobs.
            await wait_for_person(hold, "day_limit", error.message, until=await _tomorrow(hold))
        case BudgetExceeded():
            await wait_for_person(hold, "limit", error.message)
        case ContextTooSmall():
            model = await hold.model((await hold.read()).model)
            await wait_for_person(hold, "model", _too_much(error, model.name))
        case DobbyError() if isinstance(error, NEEDS_ANOTHER_MODEL):
            await wait_for_person(hold, "model", error.message)
        case Unavailable():
            await _try_later(hold, error)
        case _:
            log.error("Job %s hit an unexpected error", hold.job_id, exc_info=error)
            await _unexpected(hold, error)


def _too_much(error: ContextTooSmall, model: str) -> str:
    if error.said:
        return (
            f"What you have said takes {error.said:.0%} of what {model} can read at once. "
            "Withdraw what no longer counts, let the brief cover it, or choose a model that reads "
            "more."
        )
    return (
        f"{model} reads too little at once to work with its instructions and tools. Choose a model "
        "that reads more."
    )


async def _tomorrow(hold: Hold) -> datetime:
    """When the organisation's next day begins, which is when its day limit starts anew."""
    zone = ZoneInfo((await hold.kit.preferences.get()).timezone)
    return next_day(hold.kit.clock.now(), zone)


def _source(error: Unavailable) -> str:
    match error:
        case ModelUnavailable() | ModelInterrupted():
            return "model"
        case SandboxUnavailable():
            return "sandbox"
    return ""


async def _try_later(hold: Hold, error: Unavailable) -> None:
    stated: float | None = getattr(error, "retry_after", None)
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        source = _source(error)
        if not job.outages:
            job.trouble_since, job.trouble_with = now, source
        elif job.trouble_with != source:  # neither of them was away for the whole time
            job.trouble_with = ""
        job.outages += 1  # counted apart, because an outage may last and is nobody's mistake
        wait = max(stated or 0.0, _backoff(job.outages))
        job.activity = f"{error.message} Trying again {_after(wait)}."
        await move(session, hold.kit.events, job, JobStatus.QUEUED, at=now)
        job.wake_at = now + timedelta(seconds=wait)


async def _unexpected(hold: Hold, error: Exception) -> None:
    what = error.message if isinstance(error, DobbyError) else "Something went wrong inside Dobby."
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        job.trouble_since = job.trouble_since or now
        job.failures += 1
        if job.failures >= _ATTEMPTS:
            job.activity = (
                f"{what} It was tried {job.failures} times, so the job is paused. Nothing that was "
                "found is lost. Resume to try again."
            )
            await move(session, hold.kit.events, job, JobStatus.PAUSED, at=now)
            return
        wait = _backoff(job.failures)
        job.activity = f"{what} Trying again {_after(wait)}."
        await move(session, hold.kit.events, job, JobStatus.QUEUED, at=now)
        job.wake_at = now + timedelta(seconds=wait)


def _backoff(failures: int) -> float:
    return min(_FIRST_WAIT * 2 ** (failures - 1), _LONGEST_WAIT)


def _after(seconds: float) -> str:
    return "in less than a minute" if seconds < 60 else f"in {in_words(seconds)}"


async def recovered(hold: Hold, job: JobRow) -> None:
    """A step went well, so the next failure starts counting from the beginning."""
    if job.failures or job.outages or job.trouble_since:
        async with hold.write() as (_, row):
            row.failures = row.outages = 0
            row.trouble_since = None
