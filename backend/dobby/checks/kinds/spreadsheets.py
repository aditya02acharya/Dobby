"""Workbooks: whether the numbers follow from each other."""

import asyncio
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from itertools import takewhile

from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from dobby.checks.context import CannotCheck, CheckContext
from dobby.checks.given import added_words, given_data, passed_as_given
from dobby.checks.nature import WORKBOOKS
from dobby.checks.opening import suffix
from dobby.checks.plainly import as_shown, writes_comma
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Stage, failed, passed
from dobby.checks.words import count, listed
from dobby.checks.workbook import (
    Filled,
    Place,
    TooManyCells,
    buried_numbers,
    filled,
    is_date,
    is_formula,
    is_number,
    most_used_inputs,
    open_workbook,
    typed_over,
    value_at,
)
from dobby.contract import DeliverableKind
from dobby.sandbox.models import RecalculateResult

from .every_file import text_proof

_BOOKS = (".xlsx", ".xlsm")
_FILE = "workbook.xlsx"
_INPUTS_TRIED = 5
_TOTAL = re.compile(r"\b(?:sub-?|grand )?totals?\b|\bsum\b|\bgesamt\b|\bsumme\b", re.IGNORECASE)


class WorkbookChecker(Checker):
    """For files with formulas. A CSV file has none."""

    kinds = frozenset({DeliverableKind.SPREADSHEET, DeliverableKind.ANALYSIS})

    def applies(self, subject: Subject) -> bool:
        deliverable = subject.deliverable
        return deliverable is not None and suffix(deliverable.filename) in WORKBOOKS


async def _data(ctx: CheckContext) -> bytes:
    if suffix(ctx.deliverable.filename) not in _BOOKS:
        raise CannotCheck(
            f"Formulas in {suffix(ctx.deliverable.filename)} files cannot be read here.",
            resolution="the workbook is delivered as .xlsx, or a person has gone through it",
            to_do="Go through the workbook yourself, or tell Dobby to make it an Excel file.",
        )
    return await ctx.data()


async def book_of(ctx: CheckContext) -> Workbook:
    return await _opened(await _data(ctx))


async def _opened(data: bytes) -> Workbook:
    try:
        return await asyncio.to_thread(open_workbook, data)
    except TooManyCells as error:
        raise CannotCheck(
            "The workbook is too large to be checked cell by cell.",
            resolution="the workbook is split or summarised, and checked",
        ) from error


async def judged(
    ctx: CheckContext, find: Callable[[Workbook], list[str]], label: str, good: str
) -> CheckResult:
    """Of a workbook that somebody gave to be changed, only what the change adds is a fault."""
    book = await book_of(ctx)
    problems = await asyncio.to_thread(find, book)
    if not problems:
        return passed(good)
    given = await given_data(ctx)
    before = await asyncio.to_thread(find, await _opened(given)) if given else []
    new, old = added_words(problems, before)
    if not new:
        return passed_as_given(good, old)
    return failed(new[0], text_proof(label, new))


@dataclass(frozen=True)
class _Recalculated:
    result: RecalculateResult
    book: Workbook  # with values instead of formulas


async def _recalculated(ctx: CheckContext) -> _Recalculated:
    data = await _data(ctx)

    async def work() -> _Recalculated:
        async with ctx.workspace() as space:
            await space.put(_FILE, data)
            result = await space.sandbox.recalculate(space.id, _FILE)
            copy = await space.sandbox.result(space.id, result.result_id, result.file.name)
        return _Recalculated(result, await asyncio.to_thread(open_workbook, copy, values=True))

    return await ctx.round.once(("recalculated", ctx.deliverable.id), work)


class NoFormulaErrors(WorkbookChecker):
    key = "no_formula_errors"
    name = "No formula shows an error"
    description = "Every formula was calculated again from scratch, and none ends in an error."
    closes_when = "every formula gives a value"
    stage = Stage.SANDBOX

    async def run(self, ctx: CheckContext) -> CheckResult:
        result = (await _recalculated(ctx)).result
        wrong = [
            f"{each.cell} shows {each.error}: {each.formula}"
            for each in result.formulas
            if each.error
        ]
        if result.error_count:
            return failed(
                f"{count(result.error_count, 'formula')} ends in an error. First: "
                f"{wrong[0] if wrong else 'past the first 20,000 formulas'}",
                text_proof("Cells", wrong),
                plain=wrong[0].partition(": ")[0] + " instead of a figure." if wrong else "",
            )
        if not result.formula_count:
            return passed("It has no formulas.")
        return passed(
            f"{count(result.formula_count, 'formula')} calculated again without an error."
        )


class FormulasNotTypedOver(WorkbookChecker):
    key = "formulas_not_typed_over"
    name = "No number typed over a formula"
    description = "No typed number sits among formulas, and no assumption is buried inside them."
    closes_when = "those cells are formulas again, and each assumption has a cell of its own"

    async def run(self, ctx: CheckContext) -> CheckResult:
        return await judged(
            ctx, _typed_in, "Cells", "No typed number was found where a formula belongs."
        )


def _typed_in(book: Workbook) -> list[str]:
    typed = [
        f"{cell.place} is a typed {cell.value} between two formulas."
        for sheet in book.worksheets
        for cell in typed_over(sheet)
    ]
    buried = [
        f"The number {number} is written inside {len(places)} formulas, such as {places[0]}."
        for number, places in buried_numbers(book.worksheets).items()
    ]
    return typed + buried


class InputsDriveResults(WorkbookChecker):
    key = "inputs_drive_results"
    name = "Changing an input changes the results"
    description = "In a copy, inputs were changed and what depends on them was recalculated."
    closes_when = "changing each input moves the results that depend on it"
    stage = Stage.SANDBOX

    async def run(self, ctx: CheckContext) -> CheckResult:
        book = await book_of(ctx)
        inputs = most_used_inputs(book, _INPUTS_TRIED)
        formulas = any(is_formula(c.value) for sheet in book.worksheets for c in filled(sheet))
        if not inputs:
            totals = [str(spot) for sheet in book.worksheets for spot in _labelled_totals(sheet)]
            if totals and not formulas:
                return failed(
                    f"It has totals and no formulas, so the results were typed in: "
                    f"{listed(totals)}.",
                    plain="Its results were typed in, so they stay as they are when a figure "
                    "changes.",
                )
            return passed("No formula depends on a typed number, so there is no input to change.")
        data = await ctx.data()
        moved, dead, stuck = [], [], []
        async with ctx.workspace() as space:
            await space.put(_FILE, data)
            for where in inputs:
                before = value_at(book, where)
                changed = 0
                for value in _other_values(before):
                    result = await space.sandbox.recalculate(space.id, _FILE, {str(where): value})
                    changed = sum(each.changed and each.depends_on_set for each in result.formulas)
                    if changed:
                        moved.append(
                            f"{where}: {before} to {value} moved {count(changed, 'formula')}"
                        )
                        break
                if not changed:
                    stuck.append(where)
                    dead.append(f"Changing {where} from {before} moves no formula that reads it.")
        proof = text_proof("Inputs changed in a copy", moved + dead)
        if dead:
            plain = f"No result follows when the figure in {stuck[0]} is changed."
            return failed(dead[0], proof, plain=plain)
        return passed(
            f"{count(len(moved), 'input')} changed in a copy, and results followed.", proof
        )


def _other_values(before: object) -> Iterator[float]:
    number = float(before) if isinstance(before, int | float) else 0.0
    yield round(number * 1.1, 10) + (1 if number == 0 else 0)  # 6175.4, not 6175.400000000001
    yield number * 3 + 10  # past a threshold
    yield number / 10  # under one, such as a grant that is at its maximum already


class TotalsReconcile(WorkbookChecker):
    key = "totals_reconcile"
    name = "Totals add up"
    description = "Every row or column labelled as a total was added up again by separate code."
    closes_when = "each total equals the numbers it is a total of"
    stage = Stage.SANDBOX

    async def run(self, ctx: CheckContext) -> CheckResult:
        formulas, values = await book_of(ctx), (await _recalculated(ctx)).book
        wrong: list[_Wrong] = []
        right, comma = 0, writes_comma(ctx.records)
        for sheet in values.worksheets:
            source = formulas[sheet.title]
            for spot in _labelled_totals(sheet):
                if not _is_a_sum(source.cell(spot.row, spot.column).value):
                    continue
                difference = _difference(sheet, spot)
                if difference is None:
                    continue
                if difference:
                    shape = str(source.cell(spot.row, spot.column).number_format)
                    wrong.append(_Wrong(spot, *difference, shape))
                else:
                    right += 1
        if wrong:
            return failed(
                str(wrong[0]),
                text_proof("Totals", list(map(str, wrong))),
                plain=wrong[0].plain(comma),
            )
        return passed(f"{count(right, 'total')} added up again." if right else "It has no totals.")


@dataclass(frozen=True)
class _Wrong:
    spot: Place
    total: float
    parts: float  # what the numbers above it add up to
    number_format: str

    def __str__(self) -> str:
        return (
            f"{self.spot} is labelled a total and shows {self.total:.12g}. The numbers add up to "
            f"{self.parts:.12g}."
        )

    def plain(self, comma: bool) -> str:
        total, parts = (
            as_shown(each, self.number_format, comma=comma) for each in (self.total, self.parts)
        )
        if total == parts:  # the cell hides the digits in which they differ
            total, parts = (
                as_shown(each, "General", comma=comma) for each in (self.total, self.parts)
            )
        return f"The total in {self.spot} shows {total}, and its figures come to {parts}."


def _is_a_sum(value: object) -> bool:
    """Typed totals and sums. An average or a rate in a total row is something else."""
    if is_number(value):
        return True
    return (
        isinstance(value, str)
        and re.match(r"=\s*(?:SUM\(|\+?[A-Z$]+\d+\s*[+\-])", value) is not None
    )


def _labelled_totals(sheet: Worksheet) -> Iterator[Place]:
    """Number cells in a row that starts with a word such as "Total"."""
    for row in sheet.iter_rows():
        label = next((cell.value for cell in row if cell.value is not None), None)
        if isinstance(label, str) and _TOTAL.search(label) and len(label) < 60:
            for cell in row:
                if is_number(cell.value) and "%" not in str(cell.number_format):
                    yield Place(sheet.title, int(cell.row or 0), int(cell.column or 0))


def _difference(sheet: Worksheet, spot: Place) -> tuple[float, float] | tuple[()] | None:
    """The total and what its numbers add up to, or nothing when that is the same. None when there
    is nothing above to add."""
    total = _number(sheet, spot.row, spot.column)
    above = [(row, sheet.cell(row, spot.column).value) for row in range(spot.row - 1, 0, -1)]
    block = list(takewhile(lambda each: is_number(each[1]), _skip_gap(above)))
    if block and _is_year(block[-1][1]):
        block = block[:-1]  # a heading
    if not block:
        return None
    parts, subtotals = [], []
    for row, _ in block:
        (subtotals if _is_total_row(sheet, row) else parts).append(_number(sheet, row, spot.column))
    until_subtotal = list(takewhile(lambda each: not _is_total_row(sheet, each[0]), block))
    candidates = [
        sum(parts),
        sum(subtotals) if subtotals else None,
        sum(_number(sheet, row, spot.column) for row, _ in until_subtotal)
        if until_subtotal
        else None,
        sum(value for value in (*parts, *subtotals)),
    ]
    allowed = max(abs(total) * 1e-6, 0.005 * (len(block) + 1))
    if any(each is not None and abs(each - total) <= allowed for each in candidates):
        return ()
    return total, sum(parts)


def _is_year(value: object) -> bool:
    return isinstance(value, int) and 1900 <= value <= 2100


def _skip_gap(cells: Sequence[tuple[int, object]]) -> Sequence[tuple[int, object]]:
    return cells[1:] if cells and cells[0][1] is None else cells


def _is_total_row(sheet: Worksheet, row: int) -> bool:
    label = next((cell.value for cell in sheet[row] if cell.value is not None), None)
    return isinstance(label, str) and _TOTAL.search(label) is not None


def _number(sheet: Worksheet, row: int, column: int) -> float:
    value = sheet.cell(row, column).value
    return float(value) if isinstance(value, int | float) else 0.0


_NUMBER_AS_TEXT = re.compile(r"\s*[$€£]?\s*[+-]?\d{1,3}(?:[, ]?\d{3})*(?:\.\d+)?\s*%?\s*")
_DATE_AS_TEXT = re.compile(
    r"\s*(?:\d{4}-\d{2}-\d{2}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2} [A-Z][a-z]{2,8} \d{4})\s*"
)


class UnitsAndDatesClean(WorkbookChecker):
    key = "units_and_dates"
    name = "Units and dates are real"
    description = "Numbers and dates are stored as such, and a column does not mix units."
    closes_when = "numbers and dates are stored as values, and each column has one unit"

    async def run(self, ctx: CheckContext) -> CheckResult:
        return await judged(
            ctx,
            lambda book: [each for sheet in book.worksheets for each in _column_problems(sheet)],
            "Columns",
            "Numbers and dates are stored as values, one unit to a column.",
        )


def _column_problems(sheet: Worksheet) -> Iterator[str]:
    columns: dict[int, list[Filled]] = {}
    for cell in filled(sheet):
        columns.setdefault(cell.place.column, []).append(cell)
    for heading, *cells in columns.values():
        numbers = [each for each in cells if is_number(each.value) or is_formula(each.value)]
        texts = [each for each in cells if isinstance(each.value, str) and each not in numbers]
        as_text = [each for each in texts if _NUMBER_AS_TEXT.fullmatch(str(each.value))]
        if as_text and len(numbers) >= len(as_text):
            first = as_text[0]
            yield f"{first.place} holds {first.value} as text, so formulas leave it out."
        dates = [each for each in texts if _DATE_AS_TEXT.fullmatch(str(each.value))]
        if len(dates) > 1 or (dates and any(is_date(each.value) for each in cells)):
            first = dates[0]
            yield f"{first.place} holds the date {first.value} as text, so it does not sort."
        currencies = {mark for each in numbers for mark in _currencies(each.number_format)}
        if len(currencies) > 1:
            yield f"The column of {heading.place} mixes {listed(sorted(currencies))}."


def _currencies(number_format: str) -> list[str]:
    """Excel writes a euro as `€` or as `[$€-407]`, and `[$-409]` names no currency."""
    return re.findall(r"[$€£¥]", re.sub(r"\[\$([^-\]]*)[^\]]*\]", r"\1", number_format))
