"""What the person receives, every version of it, and the values shared between files."""

from datetime import datetime

from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import DeliverableKind, Used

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
    # What it promises about the material of the job.
    base_file_id: Mapped[str | None] = mapped_column(refers_to("files.id"), default=None)
    look_file_id: Mapped[str | None] = mapped_column(refers_to("files.id"), default=None)
    repairs: Mapped[bool] = mapped_column(default=False)
    covers_file_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    same_as: Mapped[str | None] = mapped_column(
        refers_to("deliverables.id"), index=True, default=None
    )
    used: Mapped[Used] = mapped_column(default=Used.HERE)
    beside: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime]


class DeliverableVersionRow(Base):
    """The bytes are in `Blobs` under `sha256`. Rows only change to add the rendered pages."""

    __tablename__ = "deliverable_versions"

    deliverable_id: Mapped[str] = mapped_column(owned_by("deliverables.id"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    author: Mapped[str]
    note: Mapped[str] = mapped_column(default="")
    base_version: Mapped[int | None] = mapped_column(default=None)
    size_bytes: Mapped[int]
    sha256: Mapped[BlobRef]
    text_sha256: Mapped[BlobRef | None] = mapped_column(default=None)  # its words, markers included
    picture_names: Mapped[list[str]] = mapped_column(default_factory=list)  # shown in its text
    pictures: Mapped[BlobRefs] = mapped_column(default_factory=list)  # in the order of the names
    pages: Mapped[BlobRefs] = mapped_column(default_factory=list)  # PNG of each rendered page
    pdf_sha256: Mapped[BlobRef | None] = mapped_column(default=None)  # the same pages as a PDF
    rendered_from: Mapped[str] = mapped_column(default="")  # SHA-256 of the file that was drawn
    render_note: Mapped[str] = mapped_column(default="")
    rendered_at: Mapped[datetime | None] = mapped_column(default=None)  # set even if it failed
    pdf_asked_at: Mapped[datetime | None] = mapped_column(default=None)  # until it is drawn
    # What it changed in the material it is a copy of.
    patch_sha256: Mapped[BlobRef | None] = mapped_column(default=None)  # made by git
    changes_sha256: Mapped[BlobRef | None] = mapped_column(default=None)  # contract.CodeChanges
    changes_at: Mapped[datetime | None] = mapped_column(default=None)  # set even if it failed
    created_at: Mapped[datetime]

    @property
    def page_count(self) -> int:
        return len(self.pages)


class LockedPassageRow(Base):
    __tablename__ = "locked_passages"

    id: Mapped[str] = id_column("lck")
    deliverable_id: Mapped[str] = mapped_column(owned_by("deliverables.id"), index=True)
    text: Mapped[str]
    removed: Mapped[bool] = mapped_column(default=False)  # the person deleted it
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
    previous_values: Mapped[list[str]] = mapped_column(default_factory=list)  # oldest first
    claim_id: Mapped[str | None] = mapped_column(refers_to("claims.id"), index=True, default=None)
    deliverable_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    changed_at: Mapped[datetime]
