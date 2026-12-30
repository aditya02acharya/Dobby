"""Files people supply, what they are for in a job, and what was made of them."""

from datetime import datetime
from pathlib import PurePosixPath

from sqlalchemy import UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from dobby.contract import MaterialUse, UseOrigin

from .base import (
    Base,
    BlobRef,
    BlobRefs,
    JsonDict,
    id_column,
    job_column,
    owned_by,
    refers_to,
)

_WITH_A_LOOK = frozenset({".pptx", ".potx", ".pptm", ".docx", ".dotx", ".docm"})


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
    receipt: Mapped[JsonDict] = mapped_column(default_factory=dict)  # contract.Receipt
    origin: Mapped[JsonDict] = mapped_column(default_factory=dict)  # contract.FileOrigin
    untrusted: Mapped[bool] = mapped_column(default=True)  # somebody else may have written it
    uploaded_by_id: Mapped[str | None] = mapped_column(
        refers_to("people.id"), index=True, default=None
    )
    uploaded_at: Mapped[datetime]

    @property
    def has_look(self) -> bool:
        """Whether it is of a kind whose look can be taken. Reading it may still fail."""
        return PurePosixPath(self.name).suffix.lower() in _WITH_A_LOOK


class JobFileRow(Base):
    """A file as one item of a job's material. An item that is removed keeps its row, so that its
    letter is never given to another one."""

    __tablename__ = "job_files"
    __table_args__ = (UniqueConstraint("job_id", "letter"), UniqueConstraint("job_id", "path"))

    job_id: Mapped[str] = mapped_column(owned_by("jobs.id"), primary_key=True)
    file_id: Mapped[str] = mapped_column(owned_by("files.id"), primary_key=True, index=True)
    letter: Mapped[str]  # "A" to "Z", then "AA"
    path: Mapped[str]  # its name in the job
    group: Mapped[str] = mapped_column(default="")
    use: Mapped[MaterialUse] = mapped_column(default=MaterialUse.FACTS)
    use_origin: Mapped[UseOrigin] = mapped_column(default=UseOrigin.DEFAULT)
    quotable: Mapped[bool] = mapped_column(default=True)
    show_secrets: Mapped[bool] = mapped_column(default=False)
    rules: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # contract.Rule
    rules_read_at: Mapped[datetime | None] = mapped_column(default=None)
    added_at: Mapped[datetime]
    command_id: Mapped[str | None] = mapped_column(refers_to("commands.id"), default=None)
    replaced_by: Mapped[str | None] = mapped_column(default=None)  # a letter
    removed_at: Mapped[datetime | None] = mapped_column(default=None)
    # What programs changed in the copy at work/, kept in case the sandbox loses it.
    work_patch_sha256: Mapped[BlobRef | None] = mapped_column(default=None)


class MaterialPartRow(Base):
    """A part of an item that somebody had in view, for counting how much was read."""

    __tablename__ = "material_parts"

    id: Mapped[str] = id_column("prt")
    job_id: Mapped[str] = job_column()
    file_id: Mapped[str] = mapped_column(owned_by("files.id"), index=True)
    member: Mapped[str] = mapped_column(default="")  # path inside a project
    # Characters of the file's text; pages for "looked"; 0 and 0 for "program".
    start: Mapped[int]
    end: Mapped[int]
    how: Mapped[str]  # "shown" | "looked" | "program"
    strand_id: Mapped[str | None] = mapped_column(refers_to("strands.id"), default=None)
    at: Mapped[datetime]


class LookRow(Base):
    """The look of slides or a Word document, read once for each content. It goes with the last
    file of that content: see `store/garbage.py`."""

    __tablename__ = "looks"
    __table_args__ = (UniqueConstraint("file_sha256", "reader"),)

    id: Mapped[str] = id_column("lok")
    file_sha256: Mapped[str]  # not a `BlobRef`: it does not keep the file
    reader: Mapped[int]  # version of the program that read it
    look: Mapped[JsonDict]  # contract.Look
    base_sha256: Mapped[BlobRef | None] = mapped_column(default=None)  # what new files start from
    base_name: Mapped[str] = mapped_column(default="")
    pictures: Mapped[BlobRefs] = mapped_column(default_factory=list)  # its logos
    problem: Mapped[str] = mapped_column(default="")  # why it has no look, in words
    created_at: Mapped[datetime]


class ReproductionRow(Base):
    """An attempt to see what a person reported on an untouched copy of what they gave."""

    __tablename__ = "reproductions"

    id: Mapped[str] = id_column("rep")
    job_id: Mapped[str] = job_column()
    file_id: Mapped[str] = mapped_column(owned_by("files.id"), index=True)
    command: Mapped[str]
    files: Mapped[list[JsonDict]] = mapped_column(default_factory=list)  # [{"path", "text"}] added
    failed: Mapped[bool]
    exception: Mapped[str] = mapped_column(default="")
    message: Mapped[str] = mapped_column(default="")
    place: Mapped[str] = mapped_column(default="")
    output: Mapped[str] = mapped_column(default="")
    own_assertion: Mapped[bool] = mapped_column(default=False)  # of the test, not of the program
    created_at: Mapped[datetime]
