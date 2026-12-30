"""What a job reached, decided and ended as."""

from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import EndedBy, JobStatus

from .base import Base, JsonDict, id_column, job_column, owned_by


class MilestoneRow(Base):
    __tablename__ = "milestones"

    id: Mapped[str] = id_column("mil")
    job_id: Mapped[str] = job_column()
    text: Mapped[str]
    at: Mapped[datetime]


class DecisionRow(Base):
    __tablename__ = "decisions"

    id: Mapped[str] = id_column("dec")
    job_id: Mapped[str] = job_column()
    text: Mapped[str]
    rationale: Mapped[str]
    by: Mapped[str]
    at: Mapped[datetime]


class OutcomeRow(Base):
    """What the completion gate decided. A revised job has one for each round; the newest counts."""

    __tablename__ = "outcomes"

    id: Mapped[str] = id_column("out")
    job_id: Mapped[str] = job_column()
    round: Mapped[int]
    status: Mapped[JobStatus]
    headline: Mapped[str]
    ended_by: Mapped[EndedBy] = mapped_column(default=EndedBy.HANDED_IN)
    summary: Mapped[str] = mapped_column(default="")
    gaps: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.Gap
    guesses: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.Guess
    sent: Mapped[list[str]] = mapped_column(default_factory=list)  # ids of actions
    disclosures: Mapped[list[str]] = mapped_column(default_factory=list)
    shown: Mapped[list[str]] = mapped_column(default_factory=list)
    not_tried: Mapped[list[str]] = mapped_column(default_factory=list)
    decided_at: Mapped[datetime]


class VerdictRow(Base):
    """The person's own judgement of an outcome. One for each job."""

    __tablename__ = "verdicts"

    id: Mapped[str] = id_column("ver")
    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), unique=True)
    outcome_id: Mapped[str] = mapped_column(owned_by("outcomes.id"), index=True)
    correct: Mapped[bool]
    note: Mapped[str] = mapped_column(default="")
    by: Mapped[str]
    at: Mapped[datetime]
