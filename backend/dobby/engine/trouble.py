"""What an error means for a job: wait and try again, ask a person, or stop."""

import logging
from datetime import timedelta

from dobby.budget.errors import BudgetExceeded, PriceUnknown
from dobby.contract import JobStatus
from dobby.core.errors import DobbyError, LimitReached, Unavailable
from dobby.gateway.errors import InvalidAnswer, ModelError, ModelNotAllowed
from dobby.jobs.state import move
from dobby.store.tables import JobRow

from .context import ContextTooSmall
from .forecast import in_words
from .kit import Hold, ModelUnfit
from .timekeeping import wait_for_person

log = logging.getLogger(__name__)

_FIRST_WAIT = 30.0  # seconds
_LONGEST_WAIT = 900.0
_ATTEMPTS = 3

_NEEDS_ANOTHER_MODEL = (PriceUnknown, ModelError, ModelNotAllowed, ModelUnfit)


class Suspended(Exception):
    """A tool cannot go on, for a reason that stops the whole job. The call stays open."""

    def __init__(self, cause: DobbyError) -> None:
        super().__init__(cause.message)
        self.cause = cause


def stops_the_job(error: DobbyError) -> bool:
    if isinstance(error, InvalidAnswer):
        return False  # a different question may well be answered
    return isinstance(error, (Unavailable, LimitReached, *_NEEDS_ANOTHER_MODEL))


async def handle(hold: Hold, error: Exception) -> None:
    """Leave the job in a state from which it goes on by itself or after a person's word."""
    if isinstance(error, Suspended):
        error = error.cause
    match error:
        case BudgetExceeded():
            await wait_for_person(hold, "limit", error.message)
        case ContextTooSmall():
            text = f"{error} Choose a model that can read more, or shorten the brief."
            await wait_for_person(hold, "model", text)
        case DobbyError() if isinstance(error, _NEEDS_ANOTHER_MODEL):
            await wait_for_person(hold, "model", error.message)
        case Unavailable():
            stated = getattr(error, "retry_after", None)
            await _try_later(hold, error.message, stated)
        case _:
            log.error("Job %s hit an unexpected error", hold.job_id, exc_info=error)
            await _unexpected(hold, error)


async def _try_later(hold: Hold, why: str, stated: float | None) -> None:
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        job.failures += 1
        wait = max(stated or 0.0, _backoff(job.failures))
        job.activity = f"{why} Trying again {_after(wait)}."
        await move(session, hold.kit.events, job, JobStatus.QUEUED, at=now)
        job.wake_at = now + timedelta(seconds=wait)


async def _unexpected(hold: Hold, error: Exception) -> None:
    what = error.message if isinstance(error, DobbyError) else "Something went wrong inside Dobby."
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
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
    if job.failures:
        async with hold.write() as (_, row):
            row.failures = 0
