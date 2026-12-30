"""Data files that people supply, as rows."""

import csv
import io
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

import openpyxl

from .opening import suffix

TABULAR = (".csv", ".tsv", ".xlsx", ".xlsm")
_MOST_ROWS = 1_000_000
_MISSING = frozenset({"", "na", "n/a", "nan", "null", "none", "-", "?"})


class TooManyRows(Exception):
    """The table is too long to be counted here."""


@dataclass(frozen=True)
class TableLook:
    name: str  # file, and sheet if it has several
    columns: Sequence[str]
    rows: int
    duplicates: int  # rows that repeat an earlier one in every column
    missing: dict[str, int]  # empty cells by column
    sample: Sequence[Sequence[str]]


def is_tabular(filename: str) -> bool:
    return suffix(filename) in TABULAR


def look_at_tables(filename: str, data: bytes) -> list[TableLook]:
    """Slow for large files: run it in a thread."""
    if suffix(filename) in {".csv", ".tsv"}:
        text = data.decode("utf-8-sig", "replace")
        return [_look(filename, _delimited(text))]
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheets = book.worksheets
    return [
        _look(
            f"{filename}, sheet {sheet.title}" if len(sheets) > 1 else filename,
            (["" if cell is None else str(cell) for cell in row] for row in sheet.values),
        )
        for sheet in sheets
    ]


def _delimited(text: str) -> Iterator[list[str]]:
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:20_000], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    return csv.reader(io.StringIO(text), dialect)


def _look(name: str, lines: Iterator[Sequence[str]]) -> TableLook:
    header = next((line for line in lines if any(cell.strip() for cell in line)), [])
    columns = [cell.strip() or f"column {n}" for n, cell in enumerate(header, start=1)]
    seen: set[int] = set()
    missing: Counter[str] = Counter()
    sample: list[Sequence[str]] = []
    rows = 0
    for line in lines:
        cells = [cell.strip() for cell in line]
        if not any(cells):
            continue
        rows += 1
        if rows > _MOST_ROWS:
            raise TooManyRows
        seen.add(hash(tuple(cells)))
        if len(sample) < 5:
            sample.append(cells)
        padded = cells + [""] * (len(columns) - len(cells))
        missing.update(
            c for c, cell in zip(columns, padded, strict=False) if cell.casefold() in _MISSING
        )
    return TableLook(name, columns, rows, rows - len(seen), dict(missing), sample)
