"""What is kept for later jobs, comparisons that test it, and prompt versions."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import KeptAbout

from .base import Base, JsonDict, Usd, id_column, owned_by, refers_to


class KeptRow(Base):
    """A sentence that later jobs go by. What stands here is in use."""

    __tablename__ = "kept"

    id: Mapped[str] = id_column("kpt")
    # Whose jobs it is for, who alone sees it. None: everybody's.
    person_id: Mapped[str | None] = mapped_column(owned_by("people.id"), index=True)
    by: Mapped[str]
    text: Mapped[str]
    about: Mapped[KeptAbout]
    kinds: Mapped[list[str]] = mapped_column(default_factory=list)
    offered: Mapped[bool] = mapped_column(default=False)
    suggested_by: Mapped[str] = mapped_column(default="")  # "learn@1", if Dobby worded it
    # It outlives the job that led to it, and has a retention period of its own.
    job_id: Mapped[str | None] = mapped_column(refers_to("jobs.id"), index=True, default=None)
    evidence: Mapped[str] = mapped_column(default="")
    version: Mapped[int] = mapped_column(default=1)
    last_used_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class KeptVersionRow(Base):
    """How a sentence read at each version, so that any change can be undone."""

    __tablename__ = "kept_versions"

    kept_id: Mapped[str] = mapped_column(owned_by("kept.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str]
    about: Mapped[KeptAbout]
    kinds: Mapped[list[str]] = mapped_column(default_factory=list)
    author: Mapped[str]
    created_at: Mapped[datetime]


class KeptUseRow(Base):
    """A sentence that a job goes by beside its brief, as it read then. Forgotten with it."""

    __tablename__ = "kept_uses"

    kept_id: Mapped[str] = mapped_column(owned_by("kept.id"), primary_key=True)
    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True, index=True)
    text: Mapped[str]
    by: Mapped[str] = mapped_column(default="")  # as in contract.KeptUsed
    at: Mapped[datetime]


class SuggestionRow(Base):
    """What Dobby would keep from a job, until its person has said yes. A no is remembered, so that
    nobody is asked the same again; it outlives the job."""

    __tablename__ = "suggestions"

    id: Mapped[str] = id_column("sug")
    person_id: Mapped[str] = mapped_column(owned_by("people.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(refers_to("jobs.id"), unique=True)
    text: Mapped[str]
    about: Mapped[KeptAbout]
    kinds: Mapped[list[str]] = mapped_column(default_factory=list)
    words: Mapped[str]
    earlier_job_id: Mapped[str | None] = mapped_column(refers_to("jobs.id"), default=None)
    made_by: Mapped[str]  # "learn@1": the prompt that proposed it
    refused: Mapped[bool] = mapped_column(default=False)
    at: Mapped[datetime]


class TrialRow(Base):
    __tablename__ = "trials"

    id: Mapped[str] = id_column("tri")
    # Id of a kept sentence, "prompt:<name>@<version>" or "improver:<version>:<problem>".
    subject: Mapped[str] = mapped_column(index=True)
    candidate: Mapped[str] = mapped_column(default="")  # the words that were tried
    kinds: Mapped[list[str]] = mapped_column(default_factory=list)  # of work they were tried for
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
