"""PDF, page by page."""

import logging
from typing import BinaryIO

import pypdf
from pypdf.errors import PyPdfError

from dobby.contract import Missing, Receipt

from .dates import stated_date, write_date
from .document import Extracted, lacking
from .kinds import Given
from .plain import unify
from .words import count, numbered
from .writer import TextFull, Writer, tidy

_MOST_PAGES = 3000
_FEW_CHARACTERS = 25  # a page with less is a picture, perhaps with a page number
_DAMAGED = "This PDF is damaged and could not be read."
_GENERIC_TITLES = ("untitled", "microsoft word", "(anonymous)", "powerpoint")


def read_pdf(given: Given) -> Extracted:
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # it reports every flaw of the file
    with given.open() as file:
        return _read(file, given.until)


def _read(file: BinaryIO, until: float) -> Extracted:
    try:
        reader = pypdf.PdfReader(file)
        if reader.is_encrypted and not reader.decrypt(""):
            return Extracted.unreadable("It has a password. Add a copy without one.", act="unlock")
        total = len(reader.pages)
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 (damaged files raise anything)
        return Extracted.unreadable(_DAMAGED)

    writer = Writer(until)
    scans: list[int] = []
    empty: list[int] = []
    damaged: list[int] = []
    number = 0
    try:
        for number in range(1, min(total, _MOST_PAGES) + 1):
            text = _page_text(reader, number - 1)
            if text is None:
                damaged.append(number)
            elif len(text) < _FEW_CHARACTERS:
                (scans if _has_picture(reader, number - 1) else empty).append(number)
            writer.section(f"page {number}")
            writer.paragraph(text or "")
    except TextFull:
        pass  # `number` says how far it came
    if len(damaged) == number:
        return Extracted.unreadable(_DAMAGED)
    pages = count(total, "page")
    if len(scans) + len(empty) + len(damaged) == number:
        return Extracted.unreadable(
            _without_text(scans, empty, number),
            act="look" if scans else "",
            what=pages,
            unit="page",
            total=total,
        )
    title, author, version = _facts(reader)
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=title,
        author=author,
        published_at=stated_date(writer.text),
        version=version,
        receipt=Receipt(
            what=f"{pages}, {len(empty):,} without text" if empty else pages,
            unit="page",
            total=total,
            missing=[
                *lacking(f"Dobby read only the first {number:,} pages." if number < total else ""),
                *([Missing(text=_scanned(scans), act="look")] if scans else []),
                *lacking(
                    f"{numbered('Page', damaged)} {'is' if len(damaged) == 1 else 'are'} damaged."
                    if damaged
                    else ""
                ),
            ],
        ),
    )


def _page_text(reader: pypdf.PdfReader, index: int) -> str | None:
    try:
        return unify(reader.pages[index].extract_text()).strip()
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 (one damaged page must not lose the others)
        return None


def _has_picture(reader: pypdf.PdfReader, index: int) -> bool:
    """Whether a page without text is a scan and not just empty."""
    try:
        resources = reader.pages[index].get("/Resources", {}).get_object()
        return any(
            each.get_object().get("/Subtype") in ("/Image", "/Form")
            for each in resources.get("/XObject", {}).get_object().values()
        )
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 (it is about one word in a note)
        return False


def _without_text(scans: list[int], empty: list[int], count: int) -> str:
    if len(scans) == count:
        if count == 1:
            return "It is a scan, so its words cannot be quoted."
        pages = "Both" if count == 2 else f"All {count:,}"
        return f"{pages} pages are scans, so their words cannot be quoted."
    if len(empty) == count:
        return "None of its pages has text."
    return f"{_scanned(scans)} The others have no text."


def _scanned(pages: list[int]) -> str:
    if not pages:
        return ""
    return f"{numbered('Page', pages)} {'is a scan' if len(pages) == 1 else 'are scans'}."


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
