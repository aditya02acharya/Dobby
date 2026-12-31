"""Chooses the writer for a format, and hands the file out only after proofreading it."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from pathlib import PurePosixPath

from dobby.contract import DeliverableKind
from dobby.core.errors import DobbyError, Invalid
from dobby.core.office import DECKS, WORD_FILES
from dobby.deliverables.formats import (
    MARKDOWN,
    OFFICE,
    TABLES,
    WEB_PAGES,
    WORKBOOKS,
    ending,
    formats_of,
    media_type,
)
from dobby.evidence.records import ClaimRecord
from dobby.store.tables import SourceRow

from .deck import write_deck
from .label import Label
from .look import Pattern
from .manuscript import Manuscript
from .markup import parse, readable
from .notes import SourceNotes
from .office import finished_deck, finished_word
from .packages import read_package, settled, write_package
from .page import write_page
from .plain_files import cleaned_table, finished_markdown, finished_text
from .proofread import losses, lost_citations
from .website import finished_page
from .word import write_word
from .workbook import finished_workbook

_STATUS_FILE = "NOT COMPLETE.txt"
# What is read to finish it. Any other file is handed out as it is.
OPENED = MARKDOWN | OFFICE | WEB_PAGES | TABLES.keys() | {".zip", ".txt"}


class ExportIncomplete(DobbyError):
    code = "export_incomplete"
    status = 500


@dataclass(frozen=True)
class Exported:
    data: bytes
    filename: str
    media_type: str
    notes: int


@dataclass(frozen=True)
class Original:
    """A stored version, with everything its reader needs to be told."""

    kind: DeliverableKind
    title: str
    filename: str
    data: bytes
    text: str  # its words, markers included
    written_at: datetime
    claims: Mapping[int, ClaimRecord] = field(default_factory=dict)
    sources: Mapping[str, SourceRow] = field(default_factory=dict)
    files: Mapping[str, str] = field(default_factory=dict)  # names of the material, by letter
    pictures: Mapping[str, bytes] = field(default_factory=dict)
    locked: Sequence[str] = ()  # passages that must still be there
    label: Label | None = None
    pattern: Pattern | None = None  # what it should look like, when it is written here
    zone: tzinfo = UTC  # in which the reader's days begin and end

    @property
    def is_markdown(self) -> bool:
        return ending(self.filename) in MARKDOWN


def export(original: Original, fmt: str) -> Exported:
    """Any format except PDF, which is made from the pages the sandbox draws."""
    known = formats_of(original.kind, original.filename)
    if fmt not in known:
        raise Invalid(
            f"{original.filename} cannot be downloaded as {fmt}. It is available as "
            f"{', '.join(known)}."
        )
    notes = SourceNotes(original.claims, original.sources, original.files, original.zone)
    written = _from_markdown(original, fmt, notes) if original.is_markdown else None
    data, actual = written or _from_file(original, fmt, notes)
    if f".{actual}" in OFFICE:
        data = settled(data, original.written_at)
    if notes.used or original.is_markdown:
        missing = losses(data, actual, notes.used, original.locked, original.text)
        if original.is_markdown:
            missing += lost_citations(data, actual, original.text, notes.used)
        if missing:
            raise ExportIncomplete(
                f"The {fmt} file was not handed out, because it lost {', '.join(missing[:5])}. "
                "Download another format, or report this problem with the name of the job."
            )
    if actual == "md" and original.pictures:
        files = {export_name(original.filename, "md", None): data, **original.pictures}
        data, actual = write_package(files), "zip"
    name = export_name(original.filename, actual, original.label)
    return Exported(data, name, media_type(name), len(notes.used))


def export_name(filename: str, fmt: str, label: Label | None) -> str:
    path = PurePosixPath(filename)
    own = path.suffix.lower().removeprefix(".")
    suffix = path.suffix if fmt in (own, "file") else f".{fmt}"
    state = f" ({label.short.lower()})" if label else ""
    return f"{path.stem}{state}{suffix}"


def _from_markdown(original: Original, fmt: str, notes: SourceNotes) -> tuple[bytes, str]:
    text = readable(original.data.decode("utf-8", "replace"))
    if fmt == "md":
        return finished_markdown(text, notes, original.label).encode(), fmt
    manuscript = Manuscript(
        title=readable(original.title),
        blocks=parse(text),
        notes=notes,
        written_at=original.written_at,
        label=original.label,
        pictures=original.pictures,
        pattern=original.pattern,
    )
    match fmt:
        case "docx":
            return write_word(manuscript), fmt
        case "pptx":
            return write_deck(manuscript), fmt
    return write_page(manuscript), fmt


def _from_file(original: Original, fmt: str, notes: SourceNotes) -> tuple[bytes, str]:
    data, label, suffix = original.data, original.label, ending(original.filename)
    if suffix in WORD_FILES:
        return finished_word(data, notes, label), fmt
    if suffix in DECKS:
        return finished_deck(data, notes, label), fmt
    if suffix in WORKBOOKS:
        return finished_workbook(data, original.text, notes, label), fmt
    if suffix in WEB_PAGES:
        return finished_page(data.decode("utf-8", "replace"), notes, label).encode(), fmt
    if suffix in TABLES:
        return _table(original, fmt, notes)
    if suffix == ".zip":
        return _site(original, notes), fmt
    if suffix == ".txt":
        return finished_text(data.decode("utf-8", "replace"), notes, label).encode(), fmt
    return data, fmt


def _table(original: Original, fmt: str, notes: SourceNotes) -> tuple[bytes, str]:
    """On its own when the data is all there is to say, otherwise in a zip with a text file."""
    delimiter = TABLES[ending(original.filename)]
    table, listed = cleaned_table(original.data.decode("utf-8-sig", "replace"), notes, delimiter)
    if not listed and original.label is None:
        return original.data, fmt
    files = {original.filename: table.encode()}
    if listed:
        files["Sources.txt"] = f"{listed}\n".encode()
    if original.label:
        files[_STATUS_FILE] = ("\n".join(original.label.lines) + "\n").encode()
    return write_package(files), "zip"


def _site(original: Original, notes: SourceNotes) -> bytes:
    """Each page explains its own notes, because each can be opened alone."""
    files = read_package(original.data)
    changed = original.label is not None
    for path, content in files.items():
        if ending(path) not in WEB_PAGES:
            continue
        own = SourceNotes(notes.claims, notes.sources, notes.files, notes.zone)
        page = finished_page(content.decode("utf-8", "replace"), own, original.label)
        if own.used and (missing := losses(page.encode(), "html", own.used)):
            raise ExportIncomplete(f"{path} was not handed out, because it lost {missing[0]}.")
        if own.used or original.label:
            files[path] = page.encode()
            changed = True
    if original.label:
        files[_STATUS_FILE] = ("\n".join(original.label.lines) + "\n").encode()
    return write_package(files) if changed else original.data
