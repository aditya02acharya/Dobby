"""Rounds of a job, and the cuts that make an agent's view small again."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import JobMode, RoundStatus

from .base import Base, JsonDict, Usd, job_column, owned_by
from .jobs import RULES_VERSION


class RoundRow(Base):
    """The request, or a later addition to a job that had ended."""

    __tablename__ = "rounds"

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    command_id: Mapped[str | None] = mapped_column(default=None)  # the revision that opened it
    from_round: Mapped[int | None] = mapped_column(default=None)  # whose state it started from
    by: Mapped[str]
    status: Mapped[RoundStatus] = mapped_column(default=RoundStatus.OPEN)
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None] = mapped_column(default=None)
    model: Mapped[str]
    review_model: Mapped[str | None] = mapped_column(default=None)
    mode: Mapped[JobMode] = mapped_column(default=JobMode.SUBSTANTIAL)  # as when it closed
    rules_version: Mapped[int] = mapped_column(default=RULES_VERSION)
    limits: Mapped[JsonDict] = mapped_column(default_factory=dict)  # as in force when it closed
    first_step: Mapped[int] = mapped_column(default=0)
    versions_before: Mapped[JsonDict] = mapped_column(default_factory=dict)  # {deliverable: number}
    versions_after: Mapped[JsonDict] = mapped_column(default_factory=dict)
    # As they stood at the end, for going back and for looking at the round.
    clauses: Mapped[list[JsonDict]] = mapped_column(default_factory=list)
    answers: Mapped[JsonDict] = mapped_column(default_factory=dict)
    locks: Mapped[list[JsonDict]] = mapped_column(default_factory=list)
    facts: Mapped[JsonDict] = mapped_column(default_factory=dict)  # {id: value}
    choices: Mapped[JsonDict] = mapped_column(default_factory=dict)  # {id: how it stood}
    materials: Mapped[JsonDict] = mapped_column(default_factory=dict)  # {letter: what it was for}
    checks: Mapped[list[JsonDict]] = mapped_column(default_factory=list)
    conflicts: Mapped[list[JsonDict]] = mapped_column(default_factory=list)
    spent_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    working_seconds: Mapped[float] = mapped_column(default=0.0)


class CutRow(Base):
    """What an agent has in view from here on: an opening, the last steps, and what follows."""

    __tablename__ = "cuts"

    strand_id: Mapped[str] = mapped_column(owned_by("strands.id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[str] = job_column()
    at_step: Mapped[int]
    # "start", "round", "size", "stall", "model", "equipment" or "let_go"
    reason: Mapped[str]
    tail_from: Mapped[int]  # position of the first message that is kept
    opening_id: Mapped[str] = mapped_column(owned_by("messages.id"))
    result_limit: Mapped[int]  # tokens of one result in the steps that are kept
    equipment: Mapped[str]  # hash of the instructions and the descriptions of the tools
    tokens_before: Mapped[int]
    tokens_after: Mapped[int]
    parts: Mapped[list[JsonDict]]  # agreement.Part, without its text
    created_at: Mapped[datetime]
