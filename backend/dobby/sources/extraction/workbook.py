"""Excel workbooks. Each line starts with its row number, so that cells can be referred to."""

import warnings
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, time
from itertools import zip_longest
from typing import Any, BinaryIO

import openpyxl
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._read_only import ReadOnlyWorksheet
from openpyxl.worksheet.formula import ArrayFormula

from dobby.contract import Missing, Receipt

from .document import Extracted, lacking
from .kinds import Given
from .words import count, joined
from .writer import TextFull, Writer, row, tidy

_ROWS_IN_A_PART = 200
_MOST_COLUMNS = 200
_UNCALCULATED = (
    "Some formulas have never been calculated, so Dobby sees them and not their results. If the "
    "results matter, open the workbook in Excel, save it and add it again."
)
_TOO_WIDE = f"Cells to the right of column {get_column_letter(_MOST_COLUMNS)} were not read."


@dataclass
class _Seen:
    """What a reader must know about the cells."""

    rows: int = 0
    formulas: int = 0
    uncalculated: bool = False  # a formula without a result
    flaws: set[str] = field(default_factory=set)
    empty: list[str] = field(default_factory=list)  # names of sheets


def read_workbook(given: Given) -> Extracted:
    if given.ending == "xlsb":
        return Extracted.unreadable(
            "Nothing here opens .xlsb workbooks. Save it as .xlsx and add that instead."
        )
    with given.open() as file, given.open() as again:
        with zipfile.ZipFile(file) as package:
            has_macros = "xl/vbaProject.bin" in package.namelist()
        return _read(file, again, given.until, has_macros)


def open_workbook(file: BinaryIO, *, results: bool) -> openpyxl.Workbook:
    warnings.simplefilter("ignore")  # about formatting that is not our concern
    return openpyxl.load_workbook(file, read_only=True, data_only=results)


def _read(file: BinaryIO, again: BinaryIO, until: float, has_macros: bool) -> Extracted:
    values, formulas = open_workbook(file, results=True), open_workbook(again, results=False)
    writer = Writer(until)
    notes: list[str] = []
    seen = _Seen()
    try:
        for name in values.sheetnames:
            sheet = values[name]
            if not isinstance(sheet, ReadOnlyWorksheet):
                notes.append(f"{name} is a chart and has no cells.")
                continue
            _write_sheet(writer, sheet, formulas[name], seen)
    except TextFull:
        notes.append("The workbook is very large, and its end was not read.")
    notes += sorted(seen.flaws)
    missing = lacking(*notes)
    if seen.uncalculated:
        missing.append(Missing(text=_UNCALCULATED, act="calculate"))
    what = _what(values, seen, has_macros)
    if not writer.text:
        return Extracted.unreadable("This workbook has no filled cells.", what=what)
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=tidy(str(values.properties.title or "")),
        author=tidy(str(values.properties.creator or "")).replace("openpyxl", ""),
        receipt=Receipt(what=what, unit="row", total=seen.rows, missing=missing),
    )


def _what(workbook: openpyxl.Workbook, seen: _Seen, has_macros: bool) -> str:
    names = workbook.sheetnames
    hidden = sum(workbook[name].sheet_state != "visible" for name in names)
    parts = [
        count(len(names), "sheet"),
        f"{hidden} hidden" if hidden else "",
        f"{_named(seen.empty)} empty" if seen.empty else "",
        count(seen.formulas, "formula") if seen.formulas else "",
        "with macros" if has_macros else "",
    ]
    return ", ".join(filter(None, parts))


def _named(sheets: list[str]) -> str:
    names = [tidy(name)[:40] for name in sheets]
    return joined(names if len(names) < 5 else [*names[:3], f"{len(names) - 3} more"])


def _write_sheet(
    writer: Writer, values: ReadOnlyWorksheet, formulas: ReadOnlyWorksheet, seen: _Seen
) -> None:
    hidden = "" if values.sheet_state == "visible" else " (hidden)"
    written = 0
    for number, cells in _rows(values, formulas, seen):
        if written % _ROWS_IN_A_PART == 0:
            label = f"{values.title}{hidden}"
            writer.section(f"{label} from row {number}" if written else label)
            if not written:
                writer.line(f"## Sheet {values.title}{hidden}")
                writer.line("")
            writer.line(row(["row", *(get_column_letter(i + 1) for i in range(len(cells)))]))
        writer.line(row([str(number), *cells]))
        written += 1
        seen.rows += 1
    if written:
        writer.line("")
    else:
        seen.empty.append(values.title)


def _rows(
    values: ReadOnlyWorksheet, formulas: ReadOnlyWorksheet, seen: _Seen
) -> Iterator[tuple[int, list[str]]]:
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
        seen.formulas += sum(bool(_formula(source)) for source in sources)
        for result, source in zip_longest(results[:_MOST_COLUMNS], sources[:_MOST_COLUMNS]):
            formula = "" if result is not None else _formula(source)
            cells.append(formula or _write(result))
            if formula:
                seen.uncalculated = True
        if any(value is not None for value in results[_MOST_COLUMNS:]):
            seen.flaws.add(_TOO_WIDE)
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            yield number, cells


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
