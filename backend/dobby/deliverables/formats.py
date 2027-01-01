"""What a deliverable's file is, by its name, and what it can be downloaded as."""

import mimetypes
import re
import unicodedata
from pathlib import PurePosixPath

from dobby.contract import DeliverableKind, Used
from dobby.core.office import DECKS, WORD_FILES

MARKDOWN = frozenset({".md", ".markdown"})
TABLES = {".csv": ",", ".tsv": "\t"}
WORKBOOKS = frozenset({".xlsx", ".xlsm"})
OFFICE = DECKS | WORD_FILES | WORKBOOKS  # each a zip of XML files
WEB_PAGES = frozenset({".html", ".htm"})
PICTURES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"})
_OTHER_PAGES = frozenset({DeliverableKind.SOFTWARE, DeliverableKind.DESIGN, DeliverableKind.SLIDES})
# Kinds the sandbox can turn into pages.
WITH_PAGES = frozenset({".doc", ".odt", ".rtf", ".ppt", ".odp", ".xls", ".ods", ".pdf", ".zip"}) | (
    MARKDOWN | OFFICE | WEB_PAGES | TABLES.keys() | PICTURES
)

_MEDIA_TYPES = {
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".html": "text/html",
    ".htm": "text/html",
    ".txt": "text/plain",
    ".json": "application/json",
    ".js": "text/javascript",
    ".pdf": "application/pdf",
    ".zip": "application/zip",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
}
_USUAL_ENDING = {
    DeliverableKind.SPREADSHEET: ".xlsx",
    DeliverableKind.SOFTWARE: ".zip",
    DeliverableKind.INTERACTIVE: ".html",
}
_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]')
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.IGNORECASE)
_LONGEST_NAME = 120


def ending(filename: str) -> str:
    return PurePosixPath(filename).suffix.lower()


def media_type(filename: str) -> str:
    known = _MEDIA_TYPES.get(ending(filename)) or mimetypes.guess_type(filename)[0]
    return known or "application/octet-stream"


def is_page(kind: DeliverableKind, filename: str) -> bool:
    """One web page as the form of a result, and not a site, a layout or slides."""
    return ending(filename) in WEB_PAGES and kind not in _OTHER_PAGES


def usually_used(filename: str) -> Used:
    """Of a file that nobody asked for by its use, such as one made besides."""
    suffix = ending(filename)
    if suffix == ".pdf":
        return Used.PAPER
    shown = MARKDOWN | WEB_PAGES | PICTURES | {"", ".txt", ".mp4", ".webm"}
    return Used.HERE if suffix in shown else Used.ELSEWHERE


def formats_of(kind: DeliverableKind, filename: str) -> list[str]:
    """Formats to download, the most useful first."""
    suffix = ending(filename)
    if suffix in MARKDOWN:
        if kind is DeliverableKind.SLIDES:
            return ["pptx", "pdf", "md"]
        return ["docx", "pdf", "html", "md"]
    if suffix in DECKS | WORD_FILES:
        return [suffix[1:], "pdf"]
    return [suffix[1:] or "file"]


def safe_filename(name: str, kind: DeliverableKind | None = None) -> str:
    """A name that every system accepts, without folders. With `kind`, it always has an ending."""
    name = unicodedata.normalize("NFC", name).replace("\\", "/").rstrip("/").rpartition("/")[2]
    name = " ".join(_UNSAFE.sub(" ", name).split()).strip(". ")
    if not name or _RESERVED.match(name):
        name = f"deliverable {name}".strip()
    path = PurePosixPath(name)
    suffix = path.suffix if re.fullmatch(r"\.[A-Za-z0-9]{1,8}", path.suffix) else ""
    stem = name.removesuffix(suffix) if suffix else name
    if kind and not suffix:
        suffix = _USUAL_ENDING.get(kind, ".md")
    return f"{stem[: _LONGEST_NAME - len(suffix)].rstrip('. ')}{suffix}"
