"""Effects outside the workspace."""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import Index, text
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import ActionStatus, Verb

from .base import Base, BlobRefs, id_column, job_column, refers_to


class ActionRow(Base):
    __tablename__ = "actions"
    __table_args__ = (
        Index("ix_actions_job_id_proposed_at", "job_id", "proposed_at"),
        Index(
            "ix_actions_open",
            "status",
            postgresql_where=text("status IN ('proposed', 'approved', 'executing', 'unknown')"),
        ),
    )

    id: Mapped[str] = id_column("act")  # also the idempotency key sent to the other side
    job_id: Mapped[str] = job_column(index=False)
    tool: Mapped[str]
    verb: Mapped[Verb]
    title: Mapped[str]
    destination: Mapped[str]
    destination_note: Mapped[str] = mapped_column(default="")
    terms: Mapped[str] = mapped_column(default="")
    # Canonical JSON of exactly what was approved: tool, definition hash, payload, destination,
    # terms and attached content hashes. `fingerprint` is its SHA-256 and these bytes are what runs.
    # It is not `jsonb`, which would reorder keys and rewrite numbers.
    canonical: Mapped[bytes] = mapped_column(repr=False)
    fingerprint: Mapped[str]
    attachments: Mapped[BlobRefs] = mapped_column(default_factory=list)
    preview: Mapped[str] = mapped_column(default="")
    status: Mapped[ActionStatus] = mapped_column(default=ActionStatus.PROPOSED)
    reversible: Mapped[bool] = mapped_column(default=False)
    reason: Mapped[str] = mapped_column(default="")
    exposure: Mapped[list[str]] = mapped_column(default_factory=list)
    strand_id: Mapped[str | None] = mapped_column(refers_to("strands.id"), index=True, default=None)
    replaces_id: Mapped[str | None] = mapped_column(
        refers_to("actions.id"), index=True, default=None
    )
    proposed_at: Mapped[datetime]
    expires_at: Mapped[datetime | None] = mapped_column(default=None)
    decided_by: Mapped[str | None] = mapped_column(default=None)
    decided_by_id: Mapped[str | None] = mapped_column(refers_to("people.id"), default=None)
    decided_at: Mapped[datetime | None] = mapped_column(default=None)
    guidance: Mapped[str] = mapped_column(default="")
    started_at: Mapped[datetime | None] = mapped_column(default=None)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    receipt: Mapped[str] = mapped_column(default="")

    @property
    def payload(self) -> dict[str, Any]:
        """What the fingerprinted bytes ask for. Damaged bytes ask for nothing, and the ledger
        then voids the action instead of every reader failing on it."""
        try:
            content = json.loads(self.canonical)
        except ValueError:
            return {}
        payload = content.get("payload") if isinstance(content, dict) else None
        return payload if isinstance(payload, dict) else {}
