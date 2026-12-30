"""PDF, page by page."""

import io
import logging

import pypdf
from pypdf.errors import PyPdfError

from .dates import stated_date, write_date
from .document import Extracted
from .kinds import Given
from .plain import unify
from .writer import TextFull, Writer, tidy

_MOST_PAGES = 3000
_FEW_CHARACTERS = 25  # a page with less is a picture, perhaps with a page number
_DAMAGED = "This PDF is damaged and could not be read."
_GENERIC_TITLES = ("untitled", "microsoft word", "(anonymous)", "powerpoint")


def read_pdf(given: Given) -> Extracted:
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # it reports every flaw of the file
    try:
        reader = pypdf.PdfReader(io.BytesIO(given.data))
        if reader.is_encrypted and not reader.decrypt(""):
            return Extracted.unreadable(
                "This PDF is protected with a password. Save a copy without one and add that."
            )
        count = len(reader.pages)
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 (damaged files raise anything)
        return Extracted.unreadable(_DAMAGED)

    writer = Writer(given.until)
    empty: list[int] = []
    damaged: list[int] = []
    number = 0
    try:
        for number in range(1, min(count, _MOST_PAGES) + 1):
            text = _page_text(reader, number - 1)
            if text is None:
                damaged.append(number)
            elif len(text) < _FEW_CHARACTERS:
                empty.append(number)
            writer.section(f"page {number}")
            writer.paragraph(text or "")
    except TextFull:
        pass  # `number` says how far it came
    if len(damaged) == number:
        return Extracted.unreadable(_DAMAGED)
    if len(empty) + len(damaged) == number:
        return Extracted.unreadable(_scanned(count))
    title, author, version = _facts(reader)
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=title,
        author=author,
        published_at=stated_date(writer.text),
        version=version,
        note=_missing(number, count, empty, damaged),
    )


def _page_text(reader: pypdf.PdfReader, index: int) -> str | None:
    try:
        return unify(reader.pages[index].extract_text()).strip()
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 (one damaged page must not lose the others)
        return None


def _scanned(count: int) -> str:
    pages = "page is a picture" if count == 1 else f"{count} pages are pictures"
    return (
        f"This PDF looks like a scan: its {pages} without text, so nothing in it can be quoted or "
        "searched. Add a version with text recognition (OCR)."
    )


def _missing(read: int, count: int, empty: list[int], damaged: list[int]) -> str:
    """What the text does not show, in sentences."""
    notes = []
    if read < count:
        notes.append(f"Only the first {read} of {count} pages were read, because of its length.")
    if empty:
        notes.append(f"{_listed(empty)} no readable text and may be blank or scanned.")
    if damaged:
        notes.append(f"{_listed(damaged)} a defect and could not be read.")
    return " ".join(notes)


def _listed(pages: list[int]) -> str:
    listed = ", ".join(map(str, pages[:20])) + (" and more" if len(pages) > 20 else "")
    return f"Page {listed} has" if len(pages) == 1 else f"Pages {listed} have"


def _facts(reader: pypdf.PdfReader) -> tuple[str, str, str]:
    """Title, author and the file's own date, which is not the date of publication."""
    try:
        facts = reader.metadata
        if facts is None:
            return "", "", ""
        title, author = tidy(facts.title or ""), tidy(facts.author or "")
        made = facts.modification_date or facts.creation_date
    except PyPdfError, ValueError, AttributeError, TypeError:
        return "", "", ""
    if title.lower().startswith(_GENERIC_TITLES):
        title = ""
    return title, author, f"File dated {write_date(made)}" if made else ""
