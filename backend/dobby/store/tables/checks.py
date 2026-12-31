"""Checks: the only basis for calling a job complete."""

from datetime import datetime

from sqlalchemy import Index
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import CheckMethod, CheckStatus

from .base import Base, JsonDict, id_column, job_column, owned_by


class CheckRow(Base):
    __tablename__ = "checks"
    __table_args__ = (Index("ix_checks_job_id_status", "job_id", "status"),)

    id: Mapped[str] = id_column("chk")
    job_id: Mapped[str] = job_column(index=False)
    runner: Mapped[str]  # which registered check this is
    name: Mapped[str]
    description: Mapped[str] = mapped_column(default="")
    method: Mapped[CheckMethod]
    status: Mapped[CheckStatus] = mapped_column(default=CheckStatus.NOT_RUN)
    required: Mapped[bool] = mapped_column(default=True)
    clause_id: Mapped[str | None] = mapped_column(owned_by("clauses.id"), index=True, default=None)
    deliverable_id: Mapped[str | None] = mapped_column(
        owned_by("deliverables.id"), index=True, default=None
    )
    version: Mapped[int | None] = mapped_column(default=None)  # of the deliverable it looked at
    summary: Mapped[str] = mapped_column(default="")
    proofs: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.Proof
    shows: Mapped[str] = mapped_column(default="")  # what it proved, in one sentence
    not_tried: Mapped[list[str]] = mapped_column(default_factory=list)
    resolution: Mapped[str] = mapped_column(default="")  # completes "Closes when …"
    # What is wrong and what to do about it, for the person; empty: as `checks.gap_words` has it.
    plain: Mapped[str] = mapped_column(default="")
    to_do: Mapped[str] = mapped_column(default="")
    # Packages for want of which it could not run. Those that lack the same leave one gap.
    lacks: Mapped[list[str]] = mapped_column(default_factory=list)
    # Where it is, and what it is about: "claim:12", "conflict:<id>", "fact:<key>". Findings that
    # share one of these have one cause.
    spots: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.Spot
    about: Mapped[list[str]] = mapped_column(default_factory=list)
    other_reading: Mapped[str] = mapped_column(default="")  # of its line, if the result hangs on it
    own_fault: Mapped[bool] = mapped_column(default=False)  # Dobby failed to make it
    basis: Mapped[str] = mapped_column(default="")  # hash of everything the result rests on
    reviewer: Mapped[str] = mapped_column(default="")  # model that judged it
    same_model_review: Mapped[bool] = mapped_column(default=False)
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime]
    ran_at: Mapped[datetime | None] = mapped_column(default=None)
    waived_by: Mapped[str | None] = mapped_column(default=None)
    waived_reason: Mapped[str | None] = mapped_column(default=None)
    accepted_in: Mapped[int | None] = mapped_column(default=None)  # the round it was waived in
    accepted_finding: Mapped[str] = mapped_column(default="")  # and what it said then
    objection: Mapped[str] = mapped_column(default="")  # the agent's, when it left the work as is
    judged_again: Mapped[bool] = mapped_column(default=False)  # once more, without knowing that
