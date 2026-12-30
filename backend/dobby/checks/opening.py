"""Opening a finished file the way its recipient's program would."""

import io
import json
import zipfile
from collections.abc import Callable
from pathlib import PurePath

import docx
import openpyxl
import pptx
import pypdf
from PIL import Image

from dobby.contract import DeliverableKind
from dobby.deliverables.exports.packages import read_package
from dobby.deliverables.looks.parts import loose_ends

_MEDIA = (".mp4", ".webm", ".mov", ".mp3", ".wav", ".ogg", ".m4a")
_OLD_OFFICE = b"\xd0\xcf\x11\xe0"
_LARGEST = 1024 * 1024 * 1024  # bytes a package may unpack to
_EXPECTED = {
    DeliverableKind.SPREADSHEET: (".xlsx", ".xlsm", ".ods", ".csv", ".tsv"),
    DeliverableKind.SLIDES: (".md", ".pptx", ".odp", ".pdf", ".html"),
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
        return opener(data)
    except Exception as error:  # noqa: BLE001 (these libraries raise anything on a broken file)
        return f"The file does not open: {type(error).__name__}."


def _package(data: bytes) -> str | None:
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if sum(entry.file_size for entry in package.infolist()) > _LARGEST:
            return "The file unpacks to more than 1 GB."
        if broken := package.testzip():
            return f"Part of the file is damaged: {broken}."
        return None if package.namelist() else "The archive has no files in it."


def _document(data: bytes) -> str | None:
    if problem := _package(data):
        return problem
    docx.Document(io.BytesIO(data))
    return _loose_end(data)


def _presentation(data: bytes) -> str | None:
    if problem := _package(data):
        return problem
    slides = pptx.Presentation(io.BytesIO(data)).slides
    return _loose_end(data) if len(slides) else "The presentation has no slides."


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
    ".docx": _document,
    ".pptx": _presentation,
    ".xlsx": _workbook,
    ".xlsm": _workbook,
    ".zip": _package,
    ".pdf": _pdf,
    ".json": _json,
    ".ipynb": _json,
    **dict.fromkeys((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"), _image),
    **dict.fromkeys((".md", ".txt", ".csv", ".tsv", ".html", ".htm", ".svg", ".py", ".js"), _text),
}
