"""Excel workbooks. Each line starts with its row number, so that cells can be referred to."""

import io
import warnings
from collections.abc import Iterator
from datetime import datetime, time
from itertools import zip_longest
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._read_only import ReadOnlyWorksheet
from openpyxl.worksheet.formula import ArrayFormula

from .document import Extracted
from .kinds import Given
from .writer import TextFull, Writer, row, tidy

_ROWS_IN_A_PART = 200
_MOST_COLUMNS = 200
_UNCALCULATED = (
    "Some formulas have never been calculated and are shown as formulas. Recalculate the workbook "
    "to see their results."
)
_TOO_WIDE = f"Cells to the right of column {get_column_letter(_MOST_COLUMNS)} were not read."


def read_workbook(given: Given) -> Extracted:
    warnings.simplefilter("ignore")  # about formatting that is not our concern
    values = openpyxl.load_workbook(io.BytesIO(given.data), read_only=True, data_only=True)
    formulas = openpyxl.load_workbook(io.BytesIO(given.data), read_only=True)
    writer = Writer(given.until)
    notes: list[str] = []
    flaws: set[str] = set()
    try:
        for name in values.sheetnames:
            sheet = values[name]
            if not isinstance(sheet, ReadOnlyWorksheet):
                notes.append(f"{name} is a chart and has no cells.")
                continue
            flaws |= _write_sheet(writer, sheet, formulas[name])
    except TextFull:
        notes.append("The workbook is very large, and its end was not read.")
    notes += sorted(flaws)
    if not writer.text:
        return Extracted.unreadable("This workbook has no filled cells.")
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=tidy(values.properties.title or ""),
        author=tidy(values.properties.creator or "").replace("openpyxl", ""),
        note=" ".join(notes),
    )


def _write_sheet(
    writer: Writer, values: ReadOnlyWorksheet, formulas: ReadOnlyWorksheet
) -> set[str]:
    """Returns what a reader must know about cells that are not as they should be."""
    hidden = "" if values.sheet_state == "visible" else " (hidden)"
    flaws: set[str] = set()
    written = 0
    for number, cells, flaws_here in _rows(values, formulas):
        if written % _ROWS_IN_A_PART == 0:
            label = f"{values.title}{hidden}"
            writer.section(f"{label} from row {number}" if written else label)
            if not written:
                writer.line(f"## Sheet {values.title}{hidden}")
                writer.line("")
            writer.line(row(["row", *(get_column_letter(i + 1) for i in range(len(cells)))]))
        writer.line(row([str(number), *cells]))
        flaws |= flaws_here
        written += 1
    if written:
        writer.line("")
    return flaws


def _rows(
    values: ReadOnlyWorksheet, formulas: ReadOnlyWorksheet
) -> Iterator[tuple[int, list[str], set[str]]]:
    """Rows that hold something, with the formula in place of a result that was never stored."""
    for sheet in (values, formulas):
        sheet.reset_dimensions()  # some programs write a wrong size
    pairs = zip_longest(
        # Asked for a number of columns, it would fill every missing row with that many cells.
        values.iter_rows(values_only=True),  # ty: ignore[invalid-argument-type]
        formulas.iter_rows(values_only=True),  # ty: ignore[invalid-argument-type]
        fillvalue=(),
    )
    for number, (results, sources) in enumerate(pairs, 1):
        cells: list[str] = []
        flaws: set[str] = set()
        for result, source in zip_longest(results[:_MOST_COLUMNS], sources[:_MOST_COLUMNS]):
            formula = "" if result is not None else _formula(source)
            cells.append(formula or _write(result))
            if formula:
                flaws.add(_UNCALCULATED)
        if any(value is not None for value in results[_MOST_COLUMNS:]):
            flaws.add(_TOO_WIDE)
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            yield number, cells, flaws


def _formula(source: Any) -> str:
    text = source.text if isinstance(source, ArrayFormula) else source
    return text if isinstance(text, str) and text.startswith("=") else ""


def _write(value: Any) -> str:
    match value:
        case None:
            return ""
        case bool():
            return str(value).upper()
        case datetime() if value.time() == time():
            return value.date().isoformat()
        case datetime():
            return value.isoformat(" ", "seconds")
        case float():
            return format(value, ".15g")  # as a spreadsheet shows it: 0.3, not 0.30000000000000004
    return tidy(str(value))
