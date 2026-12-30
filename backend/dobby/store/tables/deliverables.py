"""What the person receives, every version of it, and the values shared between files."""

from datetime import datetime

from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import DeliverableKind

from .base import Base, BlobRef, BlobRefs, id_column, job_column, owned_by, refers_to


class DeliverableRow(Base):
    __tablename__ = "deliverables"
    __table_args__ = (UniqueConstraint("job_id", "filename"),)

    id: Mapped[str] = id_column("dlv")
    job_id: Mapped[str] = job_column(index=False)
    kind: Mapped[DeliverableKind]
    title: Mapped[str]
    filename: Mapped[str]
    media_type: Mapped[str]
    current_version: Mapped[int] = mapped_column(default=0)
    stale_reason: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime]


class DeliverableVersionRow(Base):
    """The bytes are in `Blobs` under `sha256`. Rows are never changed, except to add pages."""

    __tablename__ = "deliverable_versions"

    deliverable_id: Mapped[str] = mapped_column(owned_by("deliverables.id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    author: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    base_version: Mapped[int | None] = mapped_column(default=None)
    size_bytes: Mapped[int]
    sha256: Mapped[BlobRef]
    pages: Mapped[BlobRefs] = mapped_column(default_factory=list)  # PNG of each rendered page
    created_at: Mapped[datetime]

    @property
    def page_count(self) -> int:
        return len(self.pages)


class LockedPassageRow(Base):
    __tablename__ = "locked_passages"

    id: Mapped[str] = id_column("lck")
    deliverable_id: Mapped[str] = mapped_column(owned_by("deliverables.id"), index=True)
    text: Mapped[str]
    reason: Mapped[str] = mapped_column(default="")
    by: Mapped[str]
    created_at: Mapped[datetime]


class FactRow(Base):
    """A value that several deliverables repeat, so that a change reaches all of them."""

    __tablename__ = "facts"
    __table_args__ = (UniqueConstraint("job_id", "key"),)

    id: Mapped[str] = id_column("fct")
    job_id: Mapped[str] = job_column(index=False)
    key: Mapped[str]
    value: Mapped[str]
    unit: Mapped[str] = mapped_column(default="")
    claim_id: Mapped[str | None] = mapped_column(refers_to("claims.id"), default=None)
    deliverable_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    changed_at: Mapped[datetime]
