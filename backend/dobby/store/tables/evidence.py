"""Sources the agent opened, claims it made, and the passages that connect them."""

from datetime import datetime

from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import ClaimKind, Located, SourceKind, Support

from .base import Base, BlobRef, JsonDict, id_column, job_column, owned_by, refers_to


class SourceRow(Base):
    """A snapshot of something the agent opened. Quotes point into the stored text."""

    __tablename__ = "sources"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    id: Mapped[str] = id_column("src")
    job_id: Mapped[str] = job_column(index=False)
    number: Mapped[int]
    kind: Mapped[SourceKind]
    title: Mapped[str]
    author: Mapped[str] = mapped_column(default="")
    publisher: Mapped[str] = mapped_column(default="")
    published_at: Mapped[datetime | None] = mapped_column(default=None)
    version: Mapped[str] = mapped_column(default="")
    url: Mapped[str | None] = mapped_column(default=None)
    # Of a tool's answer: a digest of what the tool was asked. The same again is a newer answer.
    asked: Mapped[str] = mapped_column(default="")
    file_id: Mapped[str | None] = mapped_column(refers_to("files.id"), index=True, default=None)
    member: Mapped[str] = mapped_column(default="")  # path inside a project
    retrieved_at: Mapped[datetime]
    read_again_at: Mapped[datetime | None] = mapped_column(default=None)  # and it said the same
    sha256: Mapped[BlobRef]  # original bytes, which are not always kept
    text_sha256: Mapped[BlobRef]  # extracted text, UTF-8
    size_chars: Mapped[int] = mapped_column(default=0)
    private: Mapped[bool] = mapped_column(default=False)
    # Where pages, sections, sheets and tables start: [{"start": 0, "label": "page 1"}]
    outline: Mapped[list[JsonDict]] = mapped_column(default_factory=list)


class KnownAddressRow(Base):
    """A web address that the job was given: by the person, a search result or a page it read.

    Only a digest is kept. It answers one question, "did the agent make this address up?", which
    matters once the job has read private material: see `sources.known`.
    """

    __tablename__ = "known_addresses"

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(primary_key=True)


class ClaimRow(Base):
    __tablename__ = "claims"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    id: Mapped[str] = id_column("clm")
    job_id: Mapped[str] = job_column(index=False)
    number: Mapped[int]
    text: Mapped[str]
    kind: Mapped[ClaimKind]
    working: Mapped[str] = mapped_column(default="")
    input_ids: Mapped[list[str]] = mapped_column(default_factory=list)  # claims it follows from
    guesses: Mapped[list[str]] = mapped_column(default_factory=list)  # contract.Guess.ref
    warnings: Mapped[list[str]] = mapped_column(default_factory=list)
    deliverable_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    strand_id: Mapped[str | None] = mapped_column(refers_to("strands.id"), index=True, default=None)
    created_at: Mapped[datetime]


class EvidenceRow(Base):
    """`located` is decided by code and `support` by a reviewer. Neither implies the other."""

    __tablename__ = "evidence"

    id: Mapped[str] = id_column("evd")
    claim_id: Mapped[str] = mapped_column(owned_by("claims.id"), index=True)
    source_id: Mapped[str] = mapped_column(owned_by("sources.id"), index=True)
    quote: Mapped[str]
    locator: Mapped[str] = mapped_column(default="")
    start: Mapped[int | None] = mapped_column(default=None)
    end: Mapped[int | None] = mapped_column(default=None)
    before: Mapped[str] = mapped_column(default="")  # a little of the source on each side
    after: Mapped[str] = mapped_column(default="")
    located: Mapped[Located]
    support: Mapped[Support] = mapped_column(default=Support.NOT_JUDGED)
    support_note: Mapped[str] = mapped_column(default="")
    warnings: Mapped[list[str]] = mapped_column(default_factory=list)
    reviewer: Mapped[str] = mapped_column(default="")
    same_model_review: Mapped[bool] = mapped_column(default=False)
    judged_words: Mapped[str] = mapped_column(default="")  # as the deliverables then put the claim
    judged_at: Mapped[datetime | None] = mapped_column(default=None)
    challenged: Mapped[bool] = mapped_column(default=False)  # held against the other sources


class ConflictRow(Base):
    __tablename__ = "conflicts"

    id: Mapped[str] = id_column("cnf")
    job_id: Mapped[str] = job_column()
    summary: Mapped[str]
    effect: Mapped[str] = mapped_column(default="")
    claim_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    source_ids: Mapped[list[str]] = mapped_column(default_factory=list)
    positions: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # ConflictPosition
    resolved: Mapped[bool] = mapped_column(default=False)
    resolution: Mapped[str] = mapped_column(default="")
    settled_by: Mapped[str] = mapped_column(default="")  # "agent" or a person's name
    created_at: Mapped[datetime]
