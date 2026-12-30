"""The engine's own memory: agents, their messages, tool calls and notes."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import StrandRole

from .base import Base, JsonDict, VerbatimJson, id_column, job_column, owned_by, refers_to


class StrandStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"


class ToolCallState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"  # had an effect and was interrupted, so it may have happened


class NoteKind(StrEnum):
    RUNNING = "running"  # the agent's own working notes
    SUMMARY = "summary"  # stands in for superseded messages
    HANDOFF = "handoff"  # what a fresh context starts from


class StrandRow(Base):
    __tablename__ = "strands"

    id: Mapped[str] = id_column("str")
    job_id: Mapped[str] = job_column()
    role: Mapped[StrandRole]
    title: Mapped[str]
    assignment: Mapped[str] = mapped_column(default="")
    model: Mapped[str]
    status: Mapped[StrandStatus] = mapped_column(default=StrandStatus.RUNNING)
    steps: Mapped[int] = mapped_column(default=0)
    activity: Mapped[str] = mapped_column(default="")
    result: Mapped[str] = mapped_column(default="")
    # What this agent has been told: the last event that was news to it, and the brief it knows.
    told_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    told_brief: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime]
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class MessageRow(Base):
    """One message exactly as sent or received, so that a restart replays the same conversation."""

    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("strand_id", "position"),)

    id: Mapped[str] = id_column("msg")
    job_id: Mapped[str] = job_column()
    strand_id: Mapped[str] = mapped_column(owned_by("strands.id"))
    position: Mapped[int]
    step: Mapped[int] = mapped_column(default=0)
    role: Mapped[str]
    raw: Mapped[JsonDict] = mapped_column(VerbatimJson)
    model: Mapped[str] = mapped_column(default="")  # opaque reasoning replays only to its author
    tokens: Mapped[int] = mapped_column(default=0)  # estimate
    superseded: Mapped[bool] = mapped_column(default=False)  # left out of the context
    created_at: Mapped[datetime]


class ToolCallRow(Base):
    __tablename__ = "tool_calls"
    __table_args__ = (
        UniqueConstraint("message_id", "call_id"),
        Index("ix_tool_calls_job_id_state", "job_id", "state"),
    )

    id: Mapped[str] = id_column("tcl")  # what `recall` takes to reopen a result
    job_id: Mapped[str] = job_column(index=False)
    strand_id: Mapped[str] = mapped_column(owned_by("strands.id"), index=True)
    message_id: Mapped[str] = mapped_column(owned_by("messages.id"))
    call_id: Mapped[str]  # the model's id for the call
    step: Mapped[int]
    tool: Mapped[str]
    arguments: Mapped[JsonDict]
    effect: Mapped[bool]  # False means it may simply be run again after a crash
    state: Mapped[ToolCallState] = mapped_column(default=ToolCallState.PENDING)
    fingerprint: Mapped[str] = mapped_column(default="")  # call and result, for stall detection
    result: Mapped[str] = mapped_column(default="")
    data: Mapped[JsonDict] = mapped_column(default_factory=dict)
    error: Mapped[str] = mapped_column(default="")
    action_id: Mapped[str | None] = mapped_column(refers_to("actions.id"), index=True, default=None)
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class NoteRow(Base):
    __tablename__ = "notes"
    __table_args__ = (Index("ix_notes_strand_id_created_at", "strand_id", "created_at"),)

    id: Mapped[str] = id_column("not")
    job_id: Mapped[str] = job_column()
    strand_id: Mapped[str] = mapped_column(owned_by("strands.id"))
    kind: Mapped[NoteKind]
    text: Mapped[str]
    through_position: Mapped[int | None] = mapped_column(default=None)  # last message it covers
    created_at: Mapped[datetime]
