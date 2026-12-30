"""Plain text, Markdown, CSV, JSON and other files that are text already."""

import codecs
import re

from dobby.sources.outline import Section

from .document import Extracted
from .kinds import Given
from .writer import LONGEST_TEXT, tidy

_HEADING = re.compile(r"^(#{1,4})[ \t]+(.+?)[ \t#]*$", re.MULTILINE)
_FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
_ROWS_IN_A_PART = 500
_UNSTORABLE = re.compile(r"[\x00\ud800-\udfff]")
_MARKS = [
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
]


def read_text(given: Given) -> Extracted:
    return _whole(decode(given), [])


def read_markdown(given: Given) -> Extracted:
    text = decode(given)
    blank = _FENCE.sub(lambda code: " " * len(code[0]), text)  # comments in code are not headings
    headings = [
        Section(start=match.start(), label=tidy(match[2])[:200])
        for match in _HEADING.finditer(blank)
    ]
    found = _HEADING.search(blank)
    title = tidy(found[2]) if found and found[1] == "#" else ""
    return _whole(text, headings, title)


def read_table(given: Given) -> Extracted:
    """The rows as they were written, so that a quotation can be checked against the file."""
    text = decode(given)
    parts = []
    start = 0
    for number, line in enumerate(text.splitlines(keepends=True)):
        if number % _ROWS_IN_A_PART == 0:
            parts.append(
                Section(start=start, label=f"lines {number + 1}-{number + _ROWS_IN_A_PART}")
            )
        start += len(line)
    return _whole(text, parts)


def decode(given: Given) -> str:
    """By its byte order mark, what the sender said, UTF-8, and last Windows Western."""
    declared = next((name for mark, name in _MARKS if given.data.startswith(mark)), given.charset)
    for encoding in (declared, "utf-8", "cp1252"):
        try:
            return unify(given.data.decode(encoding or "utf-8"))
        except UnicodeError, LookupError:
            continue
    return unify(given.data.decode("latin-1"))


def unify(text: str) -> str:
    return _UNSTORABLE.sub("\ufffd", text.replace("\r\n", "\n").replace("\r", "\n"))


def _whole(text: str, outline: list[Section], title: str = "") -> Extracted:
    if not text.strip():
        return Extracted.unreadable("This file has no text in it.")
    note = ""
    if len(text) > LONGEST_TEXT:
        note = f"Only the first {LONGEST_TEXT:,} of {len(text):,} characters were read."
    return Extracted(
        text=text[:LONGEST_TEXT],
        outline=[section for section in outline if section.start < LONGEST_TEXT],
        title=title,
        note=note,
    )
