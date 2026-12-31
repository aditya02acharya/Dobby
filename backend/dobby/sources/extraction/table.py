"""CSV and TSV."""

import csv
import io
import re
import sys
from collections.abc import Iterable
from itertools import islice

from dobby.contract import Receipt
from dobby.sources.outline import Section

from .document import Extracted, lacking
from .kinds import Given
from .plain import beginning_only, decode, encoding_of, whole
from .words import count
from .writer import LONGEST_TEXT

_ROWS_IN_A_PART = 500
_SEPARATORS = ",;\t|"
_LOOKED_AT = 20  # rows
_NUMBER = re.compile(r"[-+]?[\d.,' ]*\d[\d.,' ]*%?|\d{4}-\d\d-\d\d.*")
_LINES_IN_A_ROW = 20  # on average, beyond which a quotation mark has no partner


def read_table(given: Given) -> Extracted:
    """The rows as they were written, so that a quotation can be checked against the file."""
    text = decode(given)
    parts = []
    start = 0
    lines = text.splitlines(keepends=True)
    for number, line in enumerate(lines):
        if number % _ROWS_IN_A_PART == 0:
            last = min(number + _ROWS_IN_A_PART, len(lines))
            parts.append(Section(start=start, label=f"lines {number + 1}-{last}"))
        start += len(line)
    return whole(given, text, parts, receipt=_receipt(given, text))


def separator_of(name: str, text: str) -> str:
    if name.lower().endswith(".tsv"):
        return "\t"
    first = text[:10_000].partition("\n")[0]
    return max(_SEPARATORS, key=first.count)


def _receipt(given: Given, text: str) -> Receipt:
    separator = separator_of(given.name, text)
    kept = text[:LONGEST_TEXT]
    first = list(islice(csv.reader(io.StringIO(kept[:200_000]), delimiter=separator), _LOOKED_AT))
    heading = _has_heading(first)
    with given.open() as file:
        everything = io.TextIOWrapper(file, encoding_of(given), "replace", newline="")
        total = _rows(everything, separator) - heading
    seen = total
    if len(kept) < len(text) or given.is_beginning:
        seen = _rows(io.StringIO(kept, newline=""), separator) - heading
    columns = max((len(cells) for cells in first), default=0)
    return Receipt(
        what=f"{count(total, 'row')}, {count(columns, 'column')}",
        unit="row",
        total=total,
        missing=lacking(beginning_only(seen, "rows", seen < total, given)),
    )


def _rows(lines: Iterable[str], separator: str) -> int:
    """Those that hold something. A cell in quotation marks can go over several lines."""
    csv.field_size_limit(sys.maxsize)
    rows = 0
    written = 0

    def counted() -> Iterable[str]:
        nonlocal written
        for line in lines:
            written += bool(line.strip())
            yield line

    for cells in csv.reader(counted(), delimiter=separator):
        rows += bool(cells)
    return written if written > max(rows, _LOOKED_AT) * _LINES_IN_A_ROW else rows


def _has_heading(rows: list[list[str]]) -> bool:
    """Only when it shows: the first row has no number in it and a later one has."""
    if len(rows) < 2 or any(_NUMBER.fullmatch(cell.strip()) for cell in rows[0]):
        return False
    return any(_NUMBER.fullmatch(cell.strip()) for cells in rows[1:] for cell in cells)
