"""Memories, comparisons that test them, and prompt versions."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import MemoryKind, MemoryStatus

from .base import Base, JsonDict, Usd, id_column, owned_by, refers_to


class MemoryRow(Base):
    __tablename__ = "memories"
    __table_args__ = (Index("ix_memories_status_kind", "status", "kind"),)

    id: Mapped[str] = id_column("mem")
    kind: Mapped[MemoryKind]
    status: Mapped[MemoryStatus]
    text: Mapped[str]
    applies_to: Mapped[str] = mapped_column(default="")
    origin: Mapped[str]  # "person" | "job"
    # Personal details belong to one person. A lesson has no owner and holds no personal details.
    person_id: Mapped[str | None] = mapped_column(owned_by("people.id"), index=True, default=None)
    # Lessons have their own retention period, so they outlive the job that taught them.
    job_id: Mapped[str | None] = mapped_column(refers_to("jobs.id"), index=True, default=None)
    proposed_by: Mapped[str] = mapped_column(default="")  # "learn@1": the prompt that proposed it
    evidence: Mapped[str] = mapped_column(default="")
    version: Mapped[int] = mapped_column(default=1)
    expires_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class MemoryVersionRow(Base):
    """How a memory read at each version, so that any change can be undone."""

    __tablename__ = "memory_versions"

    memory_id: Mapped[str] = mapped_column(owned_by("memories.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[MemoryStatus]
    text: Mapped[str]
    applies_to: Mapped[str] = mapped_column(default="")
    author: Mapped[str]
    created_at: Mapped[datetime]


class MemoryUseRow(Base):
    """A memory a job was given. `helped` is set from the job's independently checked result."""

    __tablename__ = "memory_uses"

    memory_id: Mapped[str] = mapped_column(owned_by("memories.id"), primary_key=True)
    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True, index=True)
    version: Mapped[int]
    helped: Mapped[bool | None] = mapped_column(default=None)
    at: Mapped[datetime]


class TrialRow(Base):
    __tablename__ = "trials"

    id: Mapped[str] = id_column("tri")
    # A memory id, "prompt:<name>@<version>" or "improver:<version>:<problem>".
    subject: Mapped[str] = mapped_column(index=True)
    candidate: Mapped[str] = mapped_column(default="")  # the words that were tried
    status: Mapped[str] = mapped_column(default="running")
    model: Mapped[str] = mapped_column(default="")
    planned: Mapped[int] = mapped_column(default=0)  # cases in the whole trial
    cases: Mapped[int] = mapped_column(default=0)
    better: Mapped[int] = mapped_column(default=0)
    worse: Mapped[int] = mapped_column(default=0)
    same: Mapped[int] = mapped_column(default=0)
    baseline_cost_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    candidate_cost_usd: Mapped[Usd] = mapped_column(default=Decimal(0))
    conclusion: Mapped[str] = mapped_column(default="")
    explanation: Mapped[str] = mapped_column(default="")
    results: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # one for each case
    at: Mapped[datetime]
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    lease_until: Mapped[datetime | None] = mapped_column(default=None)  # one worker runs it


class PromptVersionRow(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("name", "version", "model"),
        Index(
            "uq_prompt_versions_active",
            "name",
            "model",
            unique=True,
            postgresql_where=text("active"),
        ),
    )

    id: Mapped[str] = id_column("prm")
    name: Mapped[str]
    version: Mapped[str]
    model: Mapped[str] = mapped_column(default="")  # empty applies to every model
    active: Mapped[bool] = mapped_column(default=False)
    origin: Mapped[str]  # "shipped" | "optimised" | "person"
    text: Mapped[str]
    score: Mapped[float | None] = mapped_column(default=None)
    baseline_score: Mapped[float | None] = mapped_column(default=None)
    cases: Mapped[int] = mapped_column(default=0)
    note: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime]
