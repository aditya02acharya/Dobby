"""Opening a finished file the way its recipient's program would."""

import io
import json
import re
import zipfile
from collections.abc import Callable
from pathlib import PurePath

import openpyxl
import pypdf
from PIL import Image

from dobby.contract import DeliverableKind
from dobby.core.office import DECKS, WORD_FILES
from dobby.deliverables.exports.packages import read_package
from dobby.deliverables.formats import OFFICE
from dobby.deliverables.looks.parts import loose_ends
from dobby.sources.extraction.slides import open_slides
from dobby.sources.extraction.word import open_word

_MEDIA = (".mp4", ".webm", ".mov", ".mp3", ".wav", ".ogg", ".m4a")
_OLD_OFFICE = b"\xd0\xcf\x11\xe0"
_LARGEST = 1024 * 1024 * 1024  # bytes a package may unpack to
_MAIN_TYPE = re.compile(r"ContentType=[\"']([^\"']+\.main\+xml)[\"']")
_PAINTS = re.compile(rb"(?:^|\s)(?:f\*?|F|B\*?|b\*?|S|s|sh|Do|EI)(?=\s|$)")  # operators of a PDF
_EXPECTED = {
    DeliverableKind.SPREADSHEET: (".xlsx", ".xlsm", ".ods", ".csv", ".tsv"),
    DeliverableKind.SLIDES: (*DECKS, ".md", ".odp", ".pdf", ".html"),
    DeliverableKind.INTERACTIVE: (".html", ".htm"),  # one file that opens by itself
}


class NothingOpensIt(Exception):
    """No program here can read this kind of file, so nobody has seen it open."""


def suffix(filename: str) -> str:
    return PurePath(filename).suffix.lower()


def trouble(filename: str, data: bytes, kind: DeliverableKind) -> str | None:
    """Why the recipient could not use the file, or None. Slow: run it in a thread.

    Raises `NothingOpensIt` when that cannot be known here.
    """
    ending = suffix(filename)
    if not data.strip():
        return "The file is empty."
    expected = _EXPECTED.get(kind)
    if expected and ending not in expected:
        return f"{filename} is not a file of the kind that was promised: {kind}."
    opener = _OPENERS.get(ending) or _by_content(ending, data)
    try:
        return opener(data) or (_misnamed(ending, data) if ending in OFFICE else None)
    except Exception as error:  # noqa: BLE001 (these libraries raise anything on a broken file)
        return f"The file does not open: {type(error).__name__}."


def is_drawn(pdf: bytes) -> bool:
    """Whether any page of a PDF that opens has lines, shapes or pictures. Slow: run it in a
    thread."""
    pages = pypdf.PdfReader(io.BytesIO(pdf)).pages
    drawings = (page.get_contents() for page in pages)
    return any(each is not None and _PAINTS.search(each.get_data()) for each in drawings)


def _package(data: bytes) -> str | None:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if sum(entry.file_size for entry in package.infolist()) > _LARGEST:
            return "The file unpacks to more than 1 GB."
        if broken := package.testzip():
            return f"Part of the file is damaged: {broken}."
        return None if package.namelist() else "The archive has no files in it."


def _misnamed(ending: str, data: bytes) -> str | None:
    """Our libraries do not mind it. Office refuses a template that is called .docx, or a workbook
    called .xlsm that was saved without its macros."""
    types = read_package(data).get("[Content_Types].xml", b"")
    main = _MAIN_TYPE.search(types.decode("utf-8", "replace"))
    if main is None:
        return None
    inside = main[1].lower()
    for word, what, belongs in (
        ("template", "a template", ending[1:4] in ("dot", "pot")),
        ("macroenabled", "a file with macros", ending.endswith("m")),
    ):
        if (word in inside) != belongs:
            return (
                f"Its name ends in {ending}, and inside it is {'not ' if belongs else ''}{what}, "
                "so Office does not open it."
            )
    return None


def _document(data: bytes) -> str | None:
    if problem := _package(data):
        return problem
    open_word(io.BytesIO(data))
    return _loose_end(data)


def _presentation(data: bytes) -> str | None:
    if problem := _package(data):
        return problem
    main = open_slides(io.BytesIO(data))
    if not len(main.presentation.slides) and "template" not in main.content_type.lower():
        return "The presentation has no slides."
    return _loose_end(data)


def _loose_end(data: bytes) -> str | None:
    """Our libraries do not mind it. Word and PowerPoint say that the file is damaged."""
    missing = loose_ends(read_package(data))
    return f"The file refers to a part that is not in it: {missing[0]}." if missing else None


def _workbook(data: bytes) -> str | None:
    if problem := _package(data):
        return problem
    workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
    filled = any(cell is not None for sheet in workbook for row in sheet.values for cell in row)
    return None if filled else "Every sheet is empty."


def _pdf(data: bytes) -> str | None:
    reader = pypdf.PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        return "The file asks for a password."
    return None if len(reader.pages) else "The file has no pages."


def _image(data: bytes) -> str | None:
    with Image.open(io.BytesIO(data)) as image:
        image.verify()
    return None


def _json(data: bytes) -> str | None:
    json.loads(data)
    return None


def _text(data: bytes) -> str | None:
    data.decode("utf-8-sig")
    return None


def _by_content(ending: str, data: bytes) -> Callable[[bytes], str | None]:
    if data.startswith(b"PK"):  # OpenDocument, Java, Python and other packages
        return _package
    if ending in _MEDIA or data.startswith(_OLD_OFFICE):
        return _left_to_another_check
    if b"\0" in data:
        raise NothingOpensIt(ending)
    return _text


def _left_to_another_check(_: bytes) -> str | None:
    """A browser plays it, or it is rendered to pages."""
    return None


_OPENERS: dict[str, Callable[[bytes], str | None]] = {
    **dict.fromkeys(WORD_FILES, _document),
    **dict.fromkeys(DECKS, _presentation),
    ".xlsx": _workbook,
    ".xlsm": _workbook,
    ".zip": _package,
    ".pdf": _pdf,
    ".json": _json,
    ".ipynb": _json,
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"), _image),
    **dict.fromkeys((".md", ".txt", ".csv", ".tsv", ".html", ".htm", ".svg", ".py", ".js"), _text),
}
