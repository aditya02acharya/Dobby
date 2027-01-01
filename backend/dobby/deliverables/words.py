"""The words of any deliverable, for searching, comparing and checking."""

import asyncio
import csv
import io
import warnings
from collections.abc import Iterator
from datetime import datetime, time
from itertools import islice, zip_longest
from pathlib import PurePosixPath

import openpyxl
from openpyxl.worksheet._read_only import ReadOnlyWorksheet
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

from dobby.contract import SheetPreview
from dobby.core.errors import Invalid
from dobby.core.office import DECKS, WORD_FILES
from dobby.evidence.marks import without_markers
from dobby.sources.extraction.extractor import Extractor
from dobby.sources.extraction.table import separator_of

from .exports.packages import read_package
from .formats import MARKDOWN, TABLES, WEB_PAGES, WORKBOOKS, ending, media_type

_EXTRACTED = WEB_PAGES | WORD_FILES | DECKS | {".pdf", ".odt", ".rtf"}
_PLAIN = (
    MARKDOWN
    | TABLES.keys()
    | {".txt", ".json", ".yaml", ".yml", ".toml", ".xml", ".svg", ".sql", ".css", ".js", ".ts"}
    | {".py", ".sh", ".rb", ".go", ".rs", ".java", ".c", ".h", ".cpp", ".cs", ".php", ".r", ""}
)
_LONGEST = 5_000_000  # characters
_MOST_CELLS = 200_000
_SHOWN_ROWS, _SHOWN_COLUMNS = 200, 40


def as_text(data: bytes, filename: str) -> str | None:
    """The file itself when a person can edit it as text, or None."""
    if ending(filename) not in _PLAIN | WEB_PAGES and not media_type(filename).startswith("text/"):
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


async def words_of(data: bytes, filename: str, extractor: Extractor) -> str:
    """Empty when there are none, as in a picture. Workbook lines read `Costs!B4: 104`."""
    suffix = ending(filename)
    if suffix in WORKBOOKS:
        return await asyncio.to_thread(_workbook_text, data)
    if suffix == ".zip":
        return await _site_text(data, extractor)
    if suffix in _EXTRACTED:
        return (await extractor.extract(data, name=filename)).text
    return (as_text(data, filename) or "")[:_LONGEST]


async def _site_text(data: bytes, extractor: Extractor) -> str:
    parts = []
    for path, content in (await asyncio.to_thread(read_package, data)).items():
        if ending(path) in WEB_PAGES:
            parts.append(f"## File {path}\n\n{(await extractor.extract(content, name=path)).text}")
    return "\n\n".join(parts)[:_LONGEST]


def _workbook_text(data: bytes) -> str:
    """A formula stands in for a result that no program has stored, or the cell would look empty.

    Once any formula has a result, a program has calculated them all, and a cell without one is
    meant to look empty.
    """
    calculated = False
    lines = []
    for place, value, source in islice(_cells(data), _MOST_CELLS):
        calculated = calculated or (value is not None and value != source)
        lines.append((place, value, source))
    return "\n".join(
        f"{place}: {_shown(value)}"
        if value is not None
        else f"{place}: {_shown(source)} (not calculated yet)"
        for place, value, source in lines
        if value is not None or not calculated
    )[:_LONGEST]


def _cells(data: bytes) -> Iterator[tuple[str, object, object]]:
    """Each cell that is not empty: where it is, the value a program stored, and what was typed."""
    return (
        (f"{name}!{_letters(column)}{number}", value, source)
        for (name, results), (_, sources) in zip(
            _sheets(data, formulas=False), _sheets(data, formulas=True), strict=True
        )
        for number, pair in enumerate(zip_longest(results, sources, fillvalue=()), start=1)
        for column, (value, source) in enumerate(zip_longest(*pair))
        if value is not None or source is not None
    )


def previews(data: bytes, filename: str) -> list[SheetPreview]:
    """The top left part of each sheet, with the formulas behind its values. None of other files."""
    if ending(filename) in TABLES:
        return _table(as_text(data, filename) or "", filename)
    if ending(filename) not in WORKBOOKS:
        return []
    formulas = {
        name: {
            f"{_letters(column)}{number}": value
            for number, row in enumerate(islice(rows, _SHOWN_ROWS), start=1)
            for column, value in enumerate(row[:_SHOWN_COLUMNS])
            if isinstance(value, str) and value.startswith("=")
        }
        for name, rows in _sheets(data, formulas=True)
    }
    shown = []
    for name, sheet in _sheets(data, formulas=False):
        rows = list(islice(sheet, _SHOWN_ROWS + 1))
        cells = [
            [None if value is None else _shown(value) for value in row[:_SHOWN_COLUMNS]]
            for row in rows
        ]
        wide = any(value is not None for row in rows for value in row[_SHOWN_COLUMNS:])
        shown.append(
            SheetPreview(
                name=name,
                rows=cells[:_SHOWN_ROWS],
                formulas=formulas.get(name, {}),
                truncated=wide or len(cells) > _SHOWN_ROWS,
            )
        )
    return shown


def _table(text: str, filename: str) -> list[SheetPreview]:
    """Empty when it is no table, whatever its name says."""
    rows = csv.reader(io.StringIO(text), delimiter=separator_of(filename, text))
    try:
        found = list(islice(rows, _SHOWN_ROWS + 1))
    except csv.Error:
        return []
    cells = [[without_markers(cell) for cell in row[:_SHOWN_COLUMNS]] for row in found]
    cut = len(found) > _SHOWN_ROWS or any(len(row) > _SHOWN_COLUMNS for row in found)
    name = PurePosixPath(filename).stem
    return [SheetPreview(name=name, rows=cells[:_SHOWN_ROWS], truncated=cut)] if found else []


def _sheets(data: bytes, *, formulas: bool) -> Iterator[tuple[str, Iterator[tuple[object, ...]]]]:
    """The rows are read as they are asked for: a sheet may have a million of them."""
    try:
        with warnings.catch_warnings(action="ignore"):  # about formatting, no concern of ours
            book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=not formulas)
    except Exception as error:  # the library raises whatever it stumbles over
        raise Invalid("This workbook is damaged and cannot be opened.") from error
    for name in book.sheetnames:
        sheet = book[name]
        if isinstance(sheet, ReadOnlyWorksheet):
            sheet.reset_dimensions()  # some programs write a wrong size
            # Asked for a number of columns, it would fill every missing row with that many cells.
            yield name, sheet.iter_rows(values_only=True)


def _letters(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def _shown(value: object) -> str:
    match value:
        case ArrayFormula():
            return str(value.text)
        case DataTableFormula():
            return f"=TABLE({value.r1 or ''},{value.r2 or ''})"
        case bool():
            return str(value).upper()
        case datetime() if value.time() == time():
            return value.date().isoformat()
        case float():
            return format(value, ".15g")  # 0.3, not 0.30000000000000004
    return " ".join(str(value).split())
