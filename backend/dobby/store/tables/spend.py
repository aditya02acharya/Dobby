"""The spending ledger and the counters that make reservations atomic.

A reservation is one conditional `UPDATE` on each counter row, so parallel calls cannot together
exceed a limit that each of them would respect alone.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import CostBasis, SpendPurpose

from .base import Base, Usd, id_column, owned_by, refers_to


class SpendEntryRow(Base):
    __tablename__ = "spend_entries"
    __table_args__ = (
        Index("ix_spend_entries_job_id_at", "job_id", "at"),
        Index("ix_spend_entries_unsettled", "at", postgresql_where=text("NOT settled")),
    )

    id: Mapped[str] = id_column("spd")
    job_id: Mapped[str | None] = mapped_column(
        owned_by("jobs.id"), default=None
    )  # probes and learning have no job
    strand_id: Mapped[str | None] = mapped_column(refers_to("strands.id"), index=True, default=None)
    # What a call without a job is part of: one side of a trial, or an evaluation.
    run_id: Mapped[str] = mapped_column(default="")
    day: Mapped[date]  # the counter this entry was reserved against
    purpose: Mapped[SpendPurpose]
    model: Mapped[str]
    provider: Mapped[str] = mapped_column(default="")
    generation_id: Mapped[str] = mapped_column(default="")  # to ask the gateway what a call cost
    reserved_usd: Mapped[Usd]
    actual_usd: Mapped[Usd | None] = mapped_column(default=None)
    basis: Mapped[CostBasis] = mapped_column(default=CostBasis.UNKNOWN)
    input_tokens: Mapped[int] = mapped_column(default=0)
    cached_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    settled: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime]
    settled_at: Mapped[datetime | None] = mapped_column(default=None)


class JobBudgetRow(Base):
    __tablename__ = "job_budgets"
    __table_args__ = (CheckConstraint("reserved_usd >= 0", name="reserved_not_negative"),)

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    reserved_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    spent_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    unknown_calls: Mapped[int] = mapped_column(default=0)
    round_from_usd: Mapped[Usd] = mapped_column(default=Decimal(0))  # spent before this round
    round_started_at: Mapped[datetime | None] = mapped_column(default=None)
    closing_usd: Mapped[Usd] = mapped_column(default=Decimal(0))  # kept for the closing steps


class DayBudgetRow(Base):
    """Spending across all jobs on one day in the organisation's time zone. Outlives the jobs."""

    __tablename__ = "day_budgets"
    __table_args__ = (CheckConstraint("reserved_usd >= 0", name="reserved_not_negative"),)

    day: Mapped[date] = mapped_column(primary_key=True)
    reserved_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    spent_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    unknown_calls: Mapped[int] = mapped_column(default=0)
