"""Files people supply."""

from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, BlobRef, JsonDict, id_column, owned_by, refers_to


class FileRow(Base):
    __tablename__ = "files"

    id: Mapped[str] = id_column("fil")
    name: Mapped[str]
    media_type: Mapped[str]
    size_bytes: Mapped[int]
    sha256: Mapped[BlobRef]
    text_sha256: Mapped[BlobRef | None] = mapped_column(default=None)  # extracted text, UTF-8
    outline: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # as in `sources`
    # What the file says about itself, as in `sources`. The name is all that is certain.
    title: Mapped[str] = mapped_column(default="")
    author: Mapped[str] = mapped_column(default="")
    published_at: Mapped[datetime | None] = mapped_column(default=None)
    version: Mapped[str] = mapped_column(default="")
    private: Mapped[bool] = mapped_column(default=True)
    readable: Mapped[bool] = mapped_column(default=True)
    note: Mapped[str] = mapped_column(default="")
    uploaded_by_id: Mapped[str | None] = mapped_column(
        refers_to("people.id"), index=True, default=None
    )
    uploaded_at: Mapped[datetime]


class JobFileRow(Base):
    __tablename__ = "job_files"

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    file_id: Mapped[str] = mapped_column(owned_by("files.id"), primary_key=True, index=True)
