"""The append-only record of everything that happened, and which workers are alive."""

from datetime import datetime

from sqlalchemy import BigInteger, Identity, Index
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, JsonDict, owned_by


class EventRow(Base):
    """Written only by `EventLog.append`, which is what makes `seq` safe to resume from."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_job_id_seq", "job_id", "seq"),
        # Lanes, stalls and outcomes are a few events of one type among the thousands of a job.
        Index("ix_events_job_id_type_seq", "job_id", "type", "seq"),
    )

    seq: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True, init=False
    )
    job_id: Mapped[str | None] = mapped_column(owned_by("jobs.id"), default=None)
    type: Mapped[str]
    actor: Mapped[str]
    at: Mapped[datetime]
    data: Mapped[JsonDict]


class WorkerRow(Base):
    """A worker's heartbeat. It has no port, so this is how others learn that it is running."""

    __tablename__ = "workers"

    id: Mapped[str] = mapped_column(primary_key=True)
    version: Mapped[str]
    started_at: Mapped[datetime]
    seen_at: Mapped[datetime]
    report: Mapped[JsonDict] = mapped_column(default_factory=dict)  # its own view of its parts
