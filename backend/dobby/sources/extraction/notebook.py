"""Notebooks: the cells and what they printed. Pictures are only counted."""

import json
import re
from collections.abc import Iterator
from typing import Any

from dobby.contract import Receipt

from .document import Extracted, lacking
from .kinds import Given
from .plain import decode, unify
from .words import count
from .writer import TextFull, Writer

_COLOURS = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_KINDS = {"code": "code", "markdown": "text", "heading": "text", "raw": "text"}


def read_notebook(given: Given) -> Extracted:
    if given.is_beginning:
        return Extracted.unreadable(
            "It is too large to be read. Clear its output, save it and add it again."
        )
    book = json.loads(decode(given))
    cells = [cell for cell in _cells(book) if isinstance(cell, dict)]
    writer = Writer(given.until)
    pictures = 0
    note = ""
    try:
        for number, cell in enumerate(cells, 1):
            pictures += _write(writer, cell, number)
    except TextFull:
        note = "The notebook is very long, and its end was not read."
    if not writer.text:
        return Extracted.unreadable("This notebook is empty.")
    language = _language(book)
    parts = [
        count(len(cells), "cell"),
        language,
        count(pictures, "picture") if pictures else "",
    ]
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        receipt=Receipt(what=", ".join(filter(None, parts)), missing=lacking(note)),
    )


def _cells(book: Any) -> Iterator[Any]:
    if "cells" in book:
        yield from book["cells"]
    for sheet in book.get("worksheets", []):  # before 2015
        yield from sheet.get("cells", [])


def _language(book: dict[str, Any]) -> str:
    facts = book.get("metadata") or {}
    named = (facts.get("language_info") or {}).get("name") or (facts.get("kernelspec") or {}).get(
        "language"
    )
    return str(named or "")[:30].capitalize()


def _write(writer: Writer, cell: dict[str, Any], number: int) -> int:
    """Returns how many pictures its output has."""
    kind = _KINDS.get(str(cell.get("cell_type")), "text")
    run = cell.get("execution_count") or cell.get("prompt_number")
    label = f"cell {number}, {kind}" + (f", run {run}" if run else "")
    writer.section(label)
    writer.line(f"## {label.capitalize()}")
    writer.line(_text(cell.get("source") or cell.get("input")).rstrip("\n"))
    pictures = 0
    for output in cell.get("outputs") or []:
        if not isinstance(output, dict):
            continue
        data = output.get("data") or output
        pictures += sum(name.startswith("image/") or name in ("png", "jpeg") for name in data)
        printed = output.get("text") or data.get("text/plain") or _text(output.get("traceback"))
        if text := _COLOURS.sub("", _text(printed)).strip("\n"):
            writer.line("Printed:")
            writer.line(text)
    writer.line("")
    return pictures


def _text(value: Any) -> str:
    """A string, or a list of its lines."""
    if isinstance(value, list):
        return unify("".join(part if isinstance(part, str) else "" for part in value))
    return unify(value) if isinstance(value, str) else ""
