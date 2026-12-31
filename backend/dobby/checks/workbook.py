"""Reading a workbook's cells and the shape of its formulas."""

import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime

import openpyxl
from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.formula.translate import Translator, TranslatorError
from openpyxl.utils.cell import get_column_letter, range_boundaries
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

_MOST_CELLS = 400_000
_LARGEST = 200 * 1024 * 1024  # bytes unpacked
_CELL = re.compile(rb"<(?:\w+:)?c[\s/>]")
_ORDINARY = frozenset(
    {"0", "1", "2", "4", "7", "10", "12", "24", "30", "52", "60", "100", "360", "365", "1000"}
)


class TooManyCells(Exception):
    """The workbook is too large to look at cell by cell."""


@dataclass(frozen=True)
class Place:
    sheet: str
    row: int
    column: int

    def __str__(self) -> str:
        name = self.sheet if re.fullmatch(r"\w+", self.sheet) else f"'{self.sheet}'"
        return f"{name}!{get_column_letter(self.column)}{self.row}"


def open_workbook(data: bytes, *, values: bool = False) -> Workbook:
    with zipfile.ZipFile(io.BytesIO(data)) as package:  # a small file may unpack to gigabytes
        if sum(entry.file_size for entry in package.infolist()) > _LARGEST:
            raise TooManyCells
        # Counted before the library opens it, which takes a kilobyte of memory for each.
        sheets = [name for name in package.namelist() if "/worksheets/" in name]
        if sum(len(_CELL.findall(package.read(name))) for name in sheets) > _MOST_CELLS:
            raise TooManyCells
    book = openpyxl.load_workbook(io.BytesIO(data), data_only=values)
    if sum(sheet.max_row * sheet.max_column for sheet in book.worksheets) > _MOST_CELLS:
        raise TooManyCells
    return book


@dataclass(frozen=True)
class Filled:
    place: Place
    value: object
    number_format: str = ""


def filled(sheet: Worksheet) -> Iterator[Filled]:
    """Every cell that has something in it."""
    for row, cells in enumerate(sheet.iter_rows(), start=1):
        for column, cell in enumerate(cells, start=1):
            if cell.value is not None:
                where = Place(sheet.title, row, column)
                yield Filled(where, cell.value, str(cell.number_format))


def is_formula(value: object) -> bool:
    return isinstance(value, str) and value.startswith("=") and len(value) > 1


def is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def is_date(value: object) -> bool:
    return isinstance(value, datetime | date)


def typed_over(sheet: Worksheet) -> Iterator[Filled]:
    """Numbers that sit where the formulas on both sides say a formula belongs."""
    cells = {(each.place.row, each.place.column): each.value for each in filled(sheet)}
    for (row, column), value in cells.items():
        if not is_number(value):
            continue
        for down, across in ((1, 0), (0, 1)):
            before, after = (row - down, column - across), (row + down, column + across)
            if _same_formula(before, cells.get(before), after, cells.get(after)):
                yield Filled(Place(sheet.title, row, column), value)
                break


def _same_formula(
    before: tuple[int, int], one: object, after: tuple[int, int], other: object
) -> bool:
    """Whether the second is the first, copied to the other cell."""
    if not (is_formula(one) and is_formula(other)):
        return False
    origin, target = (f"{get_column_letter(column)}{row}" for row, column in (before, after))
    try:
        return Translator(str(one), origin=origin).translate_formula(target) == other
    except TranslatorError:
        return False


def buried_numbers(sheets: Sequence[Worksheet]) -> dict[str, list[Place]]:
    """Numbers written inside three formulas or more, which should be a cell of their own."""
    found: dict[str, list[Place]] = {}
    for sheet in sheets:
        for cell in filled(sheet):
            if is_formula(cell.value):
                numbers = {each.value for each in _tokens(cell) if each.subtype == Token.NUMBER}
                for number in numbers - _ORDINARY:
                    found.setdefault(number, []).append(cell.place)
    return {number: places for number, places in found.items() if len(places) >= 3}


def most_used_inputs(book: Workbook, most: int) -> list[Place]:
    """Typed numbers that formulas read, the most used first."""
    uses: Counter[Place] = Counter()
    for sheet in book.worksheets:
        for cell in filled(sheet):
            if is_formula(cell.value):
                for token in _tokens(cell):
                    if token.type == Token.OPERAND and token.subtype == Token.RANGE:
                        uses.update(_cells_of(token.value, sheet.title, book))
    typed = [where for where, _ in uses.most_common() if is_number(value_at(book, where))]
    return typed[:most]


def value_at(book: Workbook, where: Place) -> object:
    return book[where.sheet].cell(where.row, where.column).value


def _tokens(cell: Filled) -> list[Token]:
    return Tokenizer(str(cell.value)).items


def _cells_of(reference: str, home: str, book: Workbook) -> Iterator[Place]:
    sheet, _, cells = reference.rpartition("!")
    sheet = sheet.strip("'").replace("''", "'") or home
    if sheet not in book.sheetnames:
        return
    try:
        left, top, right, bottom = range_boundaries(cells.replace("$", ""))
    except ValueError, TypeError:
        return  # a name or a table reference
    if None in {left, top, right, bottom} or (right - left + 1) * (bottom - top + 1) > 2_000:
        return
    for row in range(top, bottom + 1):
        for column in range(left, right + 1):
            yield Place(sheet, row, column)
