"""Plain text, Markdown, programs and other files that are text already."""

import codecs
import re

from dobby.contract import Receipt
from dobby.sources.languages import format_of
from dobby.sources.outline import Section

from .document import Extracted, lacking
from .kinds import Given
from .words import count
from .writer import LONGEST_TEXT, tidy

_HEADING = re.compile(r"^(#{1,4})[ \t]+(.+?)[ \t#]*$", re.MULTILINE)
_FENCE = re.compile(r"^(```|~~~).*?^\1", re.MULTILINE | re.DOTALL)
_UNSTORABLE = re.compile(r"[\x00\ud800-\udfff]")
_SIGN_IN_A_WORD = re.compile(r"[^\W\d_][¹³][^\W\d_]")  # what was ą or ł in Polish
_CHUNK = 1024**2
_MARKS = [
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
]


def read_text(given: Given) -> Extracted:
    return whole(given, decode(given), [])


def read_markdown(given: Given) -> Extracted:
    text = decode(given)
    blank = _FENCE.sub(lambda code: " " * len(code[0]), text)  # comments in code are not headings
    headings = [
        Section(start=match.start(), label=tidy(match[2])[:200])
        for match in _HEADING.finditer(blank)
    ]
    found = _HEADING.search(blank)
    title = tidy(found[2]) if found and found[1] == "#" else ""
    return whole(given, text, headings, title)


def decode(given: Given) -> str:
    """By its byte order mark, what the sender said, UTF-8, and last those of old Windows."""
    return unify(
        given.data.decode(encoding_of(given), "ignore" if given.is_beginning else "strict")
    )


def encoding_of(given: Given) -> str:
    """One that reads all that is given, though the last character may have been cut in two.

    A program that names no encoding is an old one, and then the language decides: Polish read as
    Windows Western is text without an error in it, and wrong.
    """
    declared = next((name for mark, name in _MARKS if given.data.startswith(mark)), given.charset)
    for encoding in (declared or "utf-8", "utf-8", "cp1252", "cp1250"):
        try:
            decoder = codecs.getincrementaldecoder(encoding)()
            text = decoder.decode(given.data, final=not given.is_beginning)
        except UnicodeError, LookupError:
            continue
        if encoding == "cp1252" and encoding != declared and _SIGN_IN_A_WORD.search(text):
            continue
        return encoding
    return "latin-1"


def unify(text: str) -> str:
    return _UNSTORABLE.sub("\ufffd", text.replace("\r\n", "\n").replace("\r", "\n"))


def whole(
    given: Given,
    text: str,
    outline: list[Section],
    title: str = "",
    receipt: Receipt | None = None,
) -> Extracted:
    if not text.strip():
        return Extracted.unreadable("This file has no text in it.")
    kept = text[:LONGEST_TEXT]
    return Extracted(
        text=kept,
        outline=[section for section in outline if section.start < LONGEST_TEXT],
        title=title,
        receipt=receipt or _lines(given, text, kept),
    )


def _lines(given: Given, text: str, kept: str) -> Receipt:
    total = lines_in(text)
    if given.is_beginning:
        with given.open() as file:
            total = sum(chunk.count(b"\n") for chunk in iter(lambda: file.read(_CHUNK), b"")) + 1
    form = format_of(given.name)
    what = f"{count(total, 'line')} of {form}" if form else count(total, "line")
    return Receipt(
        what=what,
        unit="line",
        total=total,
        missing=lacking(beginning_only(lines_in(kept), "lines", len(kept) < len(text), given)),
    )


def beginning_only(read: int, noun: str, is_cut: bool, given: Given) -> str:
    """Empty when all of it was read."""
    if not is_cut and not given.is_beginning:
        return ""
    return f"Dobby read only the first {read:,} {noun} itself; programs use all of them."


def lines_in(text: str) -> int:
    """As an editor counts them. A line break at the very end starts no new line."""
    return text.count("\n") + (not text.endswith("\n"))
