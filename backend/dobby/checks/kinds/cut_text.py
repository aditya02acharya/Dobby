"""Text that a reader of a workbook sees only half of, because its column is too narrow.

A spreadsheet program lets long text run on over empty cells and cuts it at the next full one.
Widths are estimated from the letters, since the reader's fonts are not known, and only what is
clearly too long counts. Numbers and results of formulas are left out: how long they are depends on
the program that shows them.
"""

import asyncio
import unicodedata
from collections.abc import Iterator, Mapping
from typing import ClassVar

from openpyxl.cell.cell import Cell
from openpyxl.utils.cell import column_index_from_string
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from dobby.checks.context import CheckContext
from dobby.checks.given import added_words, given_data, passed_as_given
from dobby.checks.registry import CheckResult, failed, passed
from dobby.checks.words import count, quoted
from dobby.checks.workbook import Place, is_formula, open_workbook

from .every_file import text_proof
from .spreadsheets import WorkbookChecker, book_of

_USUAL_WIDTH = 8.43  # of a column nobody has set, in digits of the usual font
_USUAL_SIZE = 11.0  # points
_ROOM, _DOUBT = 1.0, 0.05  # digits, and the share of the length, by which it may be wrong
_NARROW, _WIDE = frozenset("iljtfrI.,:;'’!|()[]/- "), frozenset("mwMW@%&—…")
_WITHOUT_WIDTH = frozenset({"Mn", "Me", "Cf"})  # accents and vowel signs, as in Hindi and Arabic
_FITS_ITSELF = frozenset({"justify", "distributed", "fill"})


class TextNotCutOff(WorkbookChecker):
    key = "text_not_cut_off"
    name = "Text fits its columns"
    description = "No text in a cell is cut off by the cell beside it."
    closes_when = "those columns are wide enough, or their text is wrapped"
    since: ClassVar[int] = 2  # jobs that ended before there was this check are not held to it

    async def run(self, ctx: CheckContext) -> CheckResult:
        book = await book_of(ctx)
        cut = await asyncio.to_thread(_all_cut_off, book)
        good = "All text fits its columns or runs on over empty cells."
        if cut and (given := await given_data(ctx)):
            before = await asyncio.to_thread(_all_cut_off, open_workbook(given))
            cut, old = added_words(cut, before)
            if not cut:
                return passed_as_given(good, old)
        if cut:
            more = f" So is the text of {count(len(cut) - 1, 'more cell')}." if len(cut) > 1 else ""
            proof = text_proof("Cut off", cut)
            others = f", and so are {count(len(cut) - 1, 'other cell')}" if len(cut) > 1 else ""
            return failed(
                f"{cut[0]}, is cut off by the cell beside it.{more}",
                proof,
                plain=f"The text in {cut[0].partition(', “')[0]} is cut off by the cell beside it"
                f"{others}.",
            )
        return passed(good)


def _all_cut_off(book: Workbook) -> list[str]:
    return [each for sheet in book.worksheets for each in _cut_off(sheet)]


def _cut_off(sheet: Worksheet) -> Iterator[str]:
    if sheet.sheet_state != "visible":
        return
    widths = _widths(sheet)
    for cells in sheet.iter_rows():
        row = dict(enumerate(cells, start=1))
        for column, cell in row.items():
            text = cell.value
            if not isinstance(text, str) or is_formula(text) or not widths[column]:
                continue
            if not isinstance(cell, Cell) or _fits_itself(cell):
                continue
            length = _length(text, cell)
            if length - max(_ROOM, _DOUBT * length) > _space(row, column, widths, cell):
                place = Place(sheet.title, int(cell.row or 0), column)
                yield f"{place}, {quoted(text, most=60)}"


def _fits_itself(cell: Cell) -> bool:
    """Wrapped, made smaller, turned, or in cells that were joined to make room."""
    look, sheet = cell.alignment, cell.parent
    if sheet is not None and cell.coordinate in sheet.merged_cells:
        return True
    turned = look.wrap_text or look.shrink_to_fit or look.text_rotation
    return bool(turned or look.horizontal in _FITS_ITSELF)


def _length(text: str, cell: Cell) -> float:
    """In digits of the usual font, which is how the width of a column is given."""
    return sum(map(_width, text.strip())) * float(cell.font.sz or _USUAL_SIZE) / _USUAL_SIZE


def _width(letter: str) -> float:
    if letter in _NARROW:
        return 0.5
    if letter in _WIDE:
        return 1.5
    if unicodedata.category(letter) in _WITHOUT_WIDTH:
        return 0.0
    if unicodedata.east_asian_width(letter) in "WF":
        return 1.8
    return 1.1 if letter.isupper() else 0.95


def _space(
    row: Mapping[int, object], column: int, widths: Mapping[int, float], cell: Cell
) -> float:
    """The width of the column and of the empty ones that the text may run on over."""
    ways = {"right": (-1,), "center": (-1, 1)}.get(str(cell.alignment.horizontal), (1,))
    return widths[column] + sum(_empty(row, column, widths, way) for way in ways)


def _empty(row: Mapping[int, object], column: int, widths: Mapping[int, float], way: int) -> float:
    space, beside = 0.0, column + way
    while beside in row and getattr(row[beside], "value", None) is None:
        space += widths[beside]
        beside += way
    return float("inf") if way > 0 and beside not in row else space


def _widths(sheet: Worksheet) -> dict[int, float]:
    usual = float(str(sheet.sheet_format.defaultColWidth or _USUAL_WIDTH))
    widths = dict.fromkeys(range(1, sheet.max_column + 1), usual)
    for letter, column in sheet.column_dimensions.items():
        first = column.min or column_index_from_string(letter)
        for number in range(first, min(column.max or first, sheet.max_column) + 1):
            widths[number] = 0.0 if column.hidden else float(column.width or usual)
    return widths
