"""The desk: what needs the person, what changed, what is running and what recurs."""

from pydantic import Field

from .base import Contract, Money, Timestamp
from .enums import NotifyWhen, TriggerKind
from .jobs import Action, JobCard, Limits, Question


class Attention(Contract):
    """One decision only the person can make. Computed from records, never stored."""

    id: str
    # "question" | "approval" | "limit" | "day_limit" | "model" | "tool_change" | "unknown_action"
    # | "lesson"
    kind: str
    job_id: str | None
    job_title: str
    text: str
    detail: str = ""
    blocking: bool
    since: Timestamp
    question: Question | None = None  # so that it can be answered in place
    action: Action | None = None
    suggested_limit_usd: Money | None = None  # for "limit": enough to finish, if known


class Change(Contract):
    job_id: str
    job_title: str
    text: str
    kind: str  # "finished" | "milestone" | "deliverable" | "problem" | "decision"
    at: Timestamp


class Trigger(Contract):
    kind: TriggerKind
    cron: str = ""
    timezone: str = "UTC"
    at: Timestamp | None = None
    url: str = ""  # page watched, for page_change
    every_minutes: int = Field(default=60, ge=5, le=366 * 24 * 60)
    hook_path: str = ""  # filled by the server for webhook triggers


class StandingWork(Contract):
    id: str
    title: str
    request: str
    trigger: Trigger
    limits: Limits
    model: str | None = None
    notify: NotifyWhen
    recipients: list[str] = []
    run_if_missed: bool = True  # one catch-up run after sleep or downtime, never a backlog
    ends_at: Timestamp | None = None
    max_runs: int | None = None
    runs: int = 0
    active: bool
    end_reason: str = ""
    next_run_at: Timestamp | None = None
    last_run_at: Timestamp | None = None
    last_job_id: str | None = None
    last_change: str = ""
    created_at: Timestamp


class StandingWrite(Contract):
    title: str = Field(min_length=1, max_length=200)
    request: str = Field(min_length=1, max_length=100_000)
    trigger: Trigger
    limits: Limits | None = None
    model: str | None = None
    notify: NotifyWhen = NotifyWhen.ON_CHANGE
    recipients: list[str] = []
    run_if_missed: bool = True
    ends_at: Timestamp | None = None
    max_runs: int | None = Field(default=None, ge=1, le=1_000_000)
    active: bool = True


class Notice(Contract):
    id: str
    job_id: str | None
    standing_id: str | None
    text: str
    at: Timestamp
    read: bool


class TypicalCost(Contract):
    """What finished jobs have cost here. Absent until there are enough to say."""

    jobs: int
    median_usd: Money
    high_usd: Money  # nine in ten cost less
    median_minutes: float


class Desk(Contract):
    at: Timestamp  # when it was read; `POST /desk/seen` takes it back
    attention: list[Attention]
    changes: list[Change]
    since: Timestamp | None  # start of the "since you left" window
    running: list[JobCard]
    finished: list[JobCard]
    standing: list[StandingWork]
    notices: list[Notice]
    day_spent_usd: Money  # settled and held, all jobs, today
    day_limit_usd: Money | None = None
    typical: TypicalCost | None = None
    ready: bool  # a gateway and default model are configured
    demo: bool = False  # the scripted demonstration gateway is in use
