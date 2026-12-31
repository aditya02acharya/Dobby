"""Jobs, what the person asked for, and who may see or approve what."""

from datetime import datetime

from sqlalchemy import BigInteger, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import (
    ClauseOrigin,
    CommandKind,
    CommandStatus,
    CommandTiming,
    Effect,
    JobMode,
    JobStatus,
    Phase,
)

from .base import Base, JsonDict, id_column, job_column, owned_by, refers_to

RULES_VERSION = 2  # of the checks that a new job gets: see `checks.registry.Checker.since`


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index(
            "ix_jobs_claimable",
            "created_at",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index("ix_jobs_status_updated_at", "status", "updated_at"),
        UniqueConstraint("requested_by_id", "idempotency_key"),
    )

    id: Mapped[str] = id_column("job")
    title: Mapped[str]
    request: Mapped[str]
    mode: Mapped[JobMode] = mapped_column(default=JobMode.SUBSTANTIAL)
    # Asked to choose, compare or recommend, so options may be weighed.
    to_choose: Mapped[bool] = mapped_column(default=False)
    phase: Mapped[Phase] = mapped_column(default=Phase.TRIAGE)
    status: Mapped[JobStatus] = mapped_column(default=JobStatus.QUEUED)
    activity: Mapped[str] = mapped_column(default="")
    headline: Mapped[str] = mapped_column(default="")
    waiting_for: Mapped[str] = mapped_column(default="")  # "question", "approval", "limit", "model"

    model: Mapped[str]
    review_model: Mapped[str | None] = mapped_column(default=None)
    # Only the fields of contract.Limits that this job states. An absent field means the default.
    limits: Mapped[JsonDict]
    brief_limits: Mapped[list[JsonDict]] = mapped_column(
        default_factory=list
    )  # stated in the request: [{"field", "value", "clause_id"}]; they can only narrow
    # Which checks it needs. An ended job keeps those it was judged by until it is revised.
    rules_version: Mapped[int] = mapped_column(default=RULES_VERSION)
    prompt_versions: Mapped[dict[str, str]] = mapped_column(default_factory=dict)

    # The name is kept so that history still reads correctly after a person is removed.
    requested_by: Mapped[str]
    requested_by_id: Mapped[str | None] = mapped_column(
        refers_to("people.id"), index=True, default=None
    )
    standing_id: Mapped[str | None] = mapped_column(
        refers_to("standing_work.id"), index=True, default=None
    )
    idempotency_key: Mapped[str | None] = mapped_column(default=None)  # chosen by the client

    # Ownership by one worker. Every engine write compares `epoch`, which grows with each claim.
    lease_owner: Mapped[str | None] = mapped_column(default=None)
    lease_until: Mapped[datetime | None] = mapped_column(default=None)
    epoch: Mapped[int] = mapped_column(default=0)
    wake_at: Mapped[datetime | None] = mapped_column(default=None)  # do not claim before this

    step: Mapped[int] = mapped_column(default=0)
    progress_step: Mapped[int] = mapped_column(default=0)  # last step that produced something new
    repairs: Mapped[int] = mapped_column(default=0)
    round: Mapped[int] = mapped_column(default=1)  # grows when a finished job is revised
    stall: Mapped[JsonDict | None] = mapped_column(default=None)  # contract.Stall
    stall_level: Mapped[int] = mapped_column(default=0)  # engine.stall.Level
    stall_step: Mapped[int] = mapped_column(default=0)  # the step at which it got there
    failures: Mapped[int] = mapped_column(default=0)  # attempts in a row that ended in an error
    outages: Mapped[int] = mapped_column(default=0)  # and in a neighbour that was down
    trouble_with: Mapped[str] = mapped_column(default="")  # "model", "sandbox"; else unknown
    trouble_since: Mapped[datetime | None] = mapped_column(default=None)  # the first of those

    # Two clocks. The one named by `clock` has been running since `clock_since`.
    clock: Mapped[str] = mapped_column(default="waiting")  # "working" | "waiting" | "stopped"
    clock_since: Mapped[datetime | None] = mapped_column(default=None)
    working_seconds: Mapped[float] = mapped_column(default=0.0)
    waiting_seconds: Mapped[float] = mapped_column(default=0.0)
    unlikely_to_fit: Mapped[str | None] = mapped_column(default=None)
    round_worked_from: Mapped[float] = mapped_column(default=0.0)  # working_seconds as it opened

    # The last event of a person that was passed on to the agents it concerns.
    routed_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    closing_steps: Mapped[int | None] = mapped_column(default=None)  # left, once it is closing

    # Exposure. Once set, a bit is never cleared. A way out is the third, and every action is one.
    read_private: Mapped[bool] = mapped_column(default=False)
    read_untrusted: Mapped[bool] = mapped_column(default=False)

    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    # When it was last looked at for what to keep.
    learned_at: Mapped[datetime | None] = mapped_column(default=None)
    # Who asked for it to be deleted while a worker was acting on it. It goes once it has ended.
    delete_when_ended_by: Mapped[str | None] = mapped_column(default=None)


class JobGrantRow(Base):
    """A person other than the requester who may view the job, or also approve its actions."""

    __tablename__ = "job_grants"

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    person_id: Mapped[str] = mapped_column(owned_by("people.id"), primary_key=True, index=True)
    can_approve: Mapped[bool] = mapped_column(default=False)


class BriefRow(Base):
    """One version of the agreement. Rows are never changed."""

    __tablename__ = "briefs"

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(default="")
    audience: Mapped[str] = mapped_column(default="")
    success: Mapped[str] = mapped_column(default="")
    clauses: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # as they then stood
    author: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime]


class ClauseRow(Base):
    """A requirement as it stands now. Earlier wording is in `briefs.clauses`."""

    __tablename__ = "clauses"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    id: Mapped[str] = id_column("cls")
    job_id: Mapped[str] = job_column(index=False)
    number: Mapped[int]
    text: Mapped[str]
    origin: Mapped[ClauseOrigin]
    required: Mapped[bool] = mapped_column(default=True)
    active: Mapped[bool] = mapped_column(default=True)
    how_checked: Mapped[str] = mapped_column(default="")
    deliverable_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    words: Mapped[str] = mapped_column(default="")  # those of the person that it was read from
    command_id: Mapped[str | None] = mapped_column(default=None)  # None: the request
    round: Mapped[int] = mapped_column(default=1)
    changed_by: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.SaidLater
    # Of an assumed line, as in `questions`.
    changes: Mapped[Effect | None] = mapped_column(default=None)
    why: Mapped[str] = mapped_column(default="")
    kept_by: Mapped[str] = mapped_column(default="")  # as in contract.Clause


class QuestionRow(Base):
    """An open point, with what the work assumes about it. Without an assumption the job waits."""

    __tablename__ = "questions"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    id: Mapped[str] = id_column("qst")
    job_id: Mapped[str] = job_column(index=False)
    number: Mapped[int]  # "p2" for the agents
    text: Mapped[str]
    why: Mapped[str]
    options: Mapped[list[str]] = mapped_column(default_factory=list)
    assumption: Mapped[str] = mapped_column(default="")
    changes: Mapped[Effect]
    clause_id: Mapped[str | None] = mapped_column(default=None)  # the line it is about
    asked: Mapped[bool]  # False: noted, and shown with the result
    replaced_by: Mapped[str | None] = mapped_column(default=None)  # a later point about the same
    answer: Mapped[str | None] = mapped_column(default=None)
    agreed: Mapped[bool] = mapped_column(default=False)  # a yes to the assumption
    answered_by: Mapped[str | None] = mapped_column(default=None)
    asked_at: Mapped[datetime]
    answered_at: Mapped[datetime | None] = mapped_column(default=None)
    seen_at_step: Mapped[int | None] = mapped_column(default=None)  # an agent has read the answer

    @property
    def is_open(self) -> bool:
        return self.answer is None and self.replaced_by is None

    @property
    def is_awaited(self) -> bool:
        """The job cannot end well without an answer, because there is nothing to assume."""
        return self.is_open and not self.assumption


class CommandRow(Base):
    """An instruction from a person: received at once, applied by the engine at a step."""

    __tablename__ = "commands"
    __table_args__ = (
        UniqueConstraint("job_id", "number"),
        Index("ix_commands_job_id_at", "job_id", "at"),
        Index("ix_commands_inbox", "job_id", postgresql_where=text("status = 'received'")),
    )

    id: Mapped[str] = id_column("cmd")
    job_id: Mapped[str] = job_column(index=False)
    number: Mapped[int]  # "i12" for the agents
    round: Mapped[int] = mapped_column(default=1)
    kind: Mapped[CommandKind]
    timing: Mapped[CommandTiming]
    text: Mapped[str] = mapped_column(default="")
    clause_id: Mapped[str | None] = mapped_column(default=None)
    deliverable_id: Mapped[str | None] = mapped_column(default=None)
    passage: Mapped[str] = mapped_column(default="")
    materials_added: Mapped[list[str]] = mapped_column(default_factory=list)  # letters
    places: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.Place
    keep: Mapped[str] = mapped_column(default="now")  # "earlier": which result stays after stopping
    status: Mapped[CommandStatus] = mapped_column(default=CommandStatus.RECEIVED)
    by: Mapped[str]
    person_id: Mapped[str | None] = mapped_column(refers_to("people.id"), default=None)
    at: Mapped[datetime]
    applied_at: Mapped[datetime | None] = mapped_column(default=None)
    applied_at_step: Mapped[int | None] = mapped_column(default=None)
    strand_id: Mapped[str | None] = mapped_column(default=None)  # the one agent it is meant for
    seen_at_step: Mapped[int | None] = mapped_column(default=None)  # an agent answered with it
    # When it was read for lines of the brief, also if there was none in it.
    lines_read_at: Mapped[datetime | None] = mapped_column(default=None)
    releases: Mapped[list[str]] = mapped_column(default_factory=list)  # ids of locked_passages
    covered_by: Mapped[str | None] = mapped_column(default=None)  # who said that the brief has it
    withdrawn_at: Mapped[datetime | None] = mapped_column(default=None)
    withdrawn_by: Mapped[str | None] = mapped_column(default=None)

    @property
    def materials(self) -> list[str]:
        """As the contract calls them."""
        return self.materials_added
