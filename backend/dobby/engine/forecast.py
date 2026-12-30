"""Whether the work still fits into the time that is left. Pure functions."""

from dataclasses import dataclass
from datetime import datetime

from dobby.contract import Limits, Phase

_CHECKING_SHARE = 0.15  # of the work done so far, to check and repair it
_LEAST_CHECKING = 60.0  # seconds


@dataclass(frozen=True)
class TimeLeft:
    working: float | None  # seconds of permitted working time
    deadline: float | None  # seconds until the deadline

    @property
    def least(self) -> float | None:
        known = [value for value in (self.working, self.deadline) if value is not None]
        return min(known, default=None)

    @property
    def over(self) -> bool:
        return self.least is not None and self.least <= 0


def time_left(limits: Limits, worked: float, now: datetime) -> TimeLeft:
    working = None if limits.working_minutes is None else limits.working_minutes * 60 - worked
    deadline = None if limits.deadline_at is None else (limits.deadline_at - now).total_seconds()
    return TimeLeft(working, deadline)


def unlikely_to_fit(left: TimeLeft, phase: Phase, worked: float, *, has_draft: bool) -> str | None:
    """An early warning in words, or None. It says what it is based on and claims no precision.

    Without a draft we assume that at least as much work lies ahead as a third of what was done,
    because nothing shows that the end is near. Checking needs a share of the work done.
    """
    if left.least is None or phase in (Phase.TRIAGE, Phase.DONE):
        return None
    checking = max(_LEAST_CHECKING, worked * _CHECKING_SHARE)
    writing = 0.0 if has_draft or phase == Phase.CHECK else max(_LEAST_CHECKING, worked / 3)
    if left.least >= checking + writing:
        return None
    until = "the deadline" if left.least == left.deadline else "the permitted working time ends"
    if left.over:
        passed = (
            "The deadline has passed"
            if left.least == left.deadline
            else ("The permitted working time is used up")
        )
        return f"{passed}. What exists will be checked and delivered with its gaps."
    remaining = "there is a draft, but it" if has_draft else "there is no draft yet, and the result"
    return (
        f"{in_words(left.least)} left before {until}: {remaining} still has to be checked. "
        "The full task is unlikely to fit."
    )


def in_words(seconds: float) -> str:
    minutes = max(0, round(seconds / 60))
    if minutes < 1:
        return "Less than a minute"
    if minutes < 120:
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    if minutes < 48 * 60:
        return f"{round(minutes / 60)} hours"
    return f"{round(minutes / 1440)} days"
