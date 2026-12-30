"""Formulas as text: Excel's notation, LibreOffice's notation, and what depends on what.

LibreOffice writes `=SUM($Inputs.A1;B2)` where Excel writes `=SUM(Inputs!A1,B2)`.
"""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

type Position = tuple[int, int, int]  # sheet, row, column; all from 0
type _Block = tuple[int, int]  # n and k, for the 2**n rows or columns from k * 2**n

_LAST_ROW, _LAST_COLUMN = 2**20 - 1, 2**14 - 1
_TEXT = r'"(?:[^"]|"")*"'
_SHEET = r"\$?(?:'(?:[^']|'')+'|[^\W\d][\w]*)"
_COLUMN, _ROW = r"\$?[A-Za-z]{1,3}", r"\$?[1-9][0-9]{0,6}"
_AREA = rf"{_COLUMN}{_ROW}(?::{_COLUMN}{_ROW}|:{_COLUMN}(?!\w))?|{_COLUMN}:{_COLUMN}{_ROW}"
_LINES = rf"{_COLUMN}:{_COLUMN}|{_ROW}:{_ROW}"
_LIBRE = re.compile(
    rf"(?P<text>{_TEXT})"
    # The same cells on a row of sheets, `$Jan.A1:$Mar.B2`, which Excel writes `Jan:Mar!A1:B2`.
    rf"|(?<![\w.])(?P<first>{_SHEET})\.(?P<corner>{_COLUMN}{_ROW})"
    rf":(?P<last>{_SHEET})\.(?P<opposite>{_COLUMN}{_ROW})(?!\w)"
    rf"|(?<![\w.])(?:(?P<sheet>{_SHEET})\.)?(?P<area>{_AREA}|{_LINES})(?![\w(.])"
    r"|(?P<name>[^\W\d][\w.]*)(?!\()|(?P<mark>[;|{}])"
)
_EXCEL = re.compile(rf"(?P<text>{_TEXT})|(?P<sheet>{_SHEET})!|(?P<mark>[,;{{}}])", re.IGNORECASE)


@dataclass(frozen=True)
class Area:
    sheet: int
    top: int
    left: int
    bottom: int
    right: int


def to_excel(formula: str) -> str:
    def rewrite(match: re.Match[str]) -> str:
        if sheet := match["sheet"]:
            return f"{sheet.removeprefix('$')}!{match['area']}"
        if match["first"]:
            sheets = quote_sheet(_plain(match["first"]) + ":" + _plain(match["last"]), ":")
            corner, opposite = match["corner"], match["opposite"]
            return f"{sheets}!{corner}" + ("" if corner == opposite else f":{opposite}")
        return {";": ",", "|": ";"}.get(match[0], match[0])

    return _LIBRE.sub(rewrite, formula)


def from_excel(formula: str) -> str:
    in_array = False

    def rewrite(match: re.Match[str]) -> str:
        nonlocal in_array
        if sheet := match["sheet"]:
            return f"${sheet.removeprefix('$')}."
        if match["mark"] in ("{", "}"):
            in_array = match["mark"] == "{"
        return {",": ";", ";": "|" if in_array else ";"}.get(match[0], match[0])

    return _EXCEL.sub(rewrite, formula)


class References:
    """Finds the cells a formula reads. `names` holds named ranges and tables."""

    def __init__(self, sheets: list[str], names: Mapping[str, str | Area]) -> None:
        self._sheets = {name.lower(): number for number, name in enumerate(sheets)}
        self._names = {name.lower(): meaning for name, meaning in names.items()}

    def of(self, formula: str, home: int, _seen: frozenset[str] = frozenset()) -> list[Area]:
        found: list[Area] = []
        for match in _LIBRE.finditer(formula):
            if match["area"]:
                sheet = self._sheet(match["sheet"], home)
                if sheet is not None:
                    found.append(_area(sheet, match["area"]))
            elif match["first"]:
                first, last = self._sheet(match["first"], home), self._sheet(match["last"], home)
                if first is not None and last is not None:
                    cells = f"{match['corner']}:{match['opposite']}"
                    row = range(min(first, last), max(first, last) + 1)
                    found += [_area(sheet, cells) for sheet in row]
            elif (name := (match["name"] or "").lower()) in self._names and name not in _seen:
                meaning = self._names[name]
                if isinstance(meaning, Area):
                    found.append(meaning)
                else:
                    found += self.of(meaning, home, _seen | {name})
        return found

    def _sheet(self, name: str | None, home: int) -> int | None:
        if name is None:
            return home
        return self._sheets.get(_plain(name).lower())


def dependants(reads: Mapping[Position, list[Area]], start: Iterable[Position]) -> set[Position]:
    """Formula cells that read a starting cell, directly or through other formulas.

    Areas are filed as blocks whose sides are powers of two. A cell lies in one block of each
    shape, so finding its readers takes a few lookups however many formulas there are.
    """
    readers: defaultdict[tuple[int, _Block, _Block], list[Position]] = defaultdict(list)
    shapes: set[tuple[int, int]] = set()
    for reader, areas in reads.items():
        for area in areas:
            columns = list(_blocks(area.left, area.right))
            for rows in _blocks(area.top, area.bottom):
                for across in columns:
                    readers[area.sheet, rows, across].append(reader)
                    shapes.add((rows[0], across[0]))
    found: set[Position] = set()
    queue = list(start)
    while queue:
        sheet, row, column = queue.pop()
        for tall, wide in shapes:
            block = sheet, (tall, row >> tall), (wide, column >> wide)
            new = set(readers.pop(block, ())) - found  # popped: its readers are all known now
            found |= new
            queue.extend(new)
    return found


def _blocks(first: int, last: int) -> Iterator[_Block]:
    """Cut a range into blocks of 2**n that start at a multiple of 2**n."""
    while first <= last:
        level = (last - first + 1).bit_length() - 1
        if first:
            level = min(level, (first & -first).bit_length() - 1)
        yield level, first >> level
        first += 1 << level


def address(sheet_name: str, row: int, column: int) -> str:
    """`Sheet!A1`, quoted the way Excel does it when the name needs it."""
    letters = ""
    column += 1
    while column:
        column, letter = divmod(column - 1, 26)
        letters = chr(65 + letter) + letters
    return f"{quote_sheet(sheet_name)}!{letters}{row + 1}"


def quote_sheet(name: str, allowed: str = "") -> str:
    if re.fullmatch(rf"[^\W\d][\w{allowed}]*", name):
        return name
    return "'" + name.replace("'", "''") + "'"


def _plain(sheet: str) -> str:
    """The name behind `$Sheet` or `$'My Sheet'`."""
    sheet = sheet.removeprefix("$")
    return sheet[1:-1].replace("''", "'") if sheet.startswith("'") else sheet


def split_address(text: str) -> tuple[str, int, int] | None:
    """The sheet name, row and column of a single cell, or None when it is not one."""
    sheet, _, cell = text.rpartition("!")
    if not sheet or not re.fullmatch(_COLUMN + _ROW, cell):
        return None
    row, column = _corner(cell)
    if row is None or row > _LAST_ROW or column is None or column > _LAST_COLUMN:
        return None
    return _plain(sheet), row, column


def _area(sheet: int, text: str) -> Area:
    first, _, last = text.partition(":")
    top, left = _corner(first)
    bottom, right = _corner(last or first)
    rows = sorted((top or 0, _LAST_ROW if bottom is None else bottom))
    columns = sorted((left or 0, _LAST_COLUMN if right is None else right))
    return Area(sheet, rows[0], columns[0], rows[1], columns[1])


def _corner(text: str) -> tuple[int | None, int | None]:
    plain = text.replace("$", "")
    letters = plain.rstrip("0123456789")
    digits = plain[len(letters) :]
    column = None
    for letter in letters.upper():
        column = ((column or 0) if column is None else column + 1) * 26 + ord(letter) - 65
    return (int(digits) - 1 if digits else None), column
