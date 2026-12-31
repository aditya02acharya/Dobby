"""A choice as a workbook in which the reader can weigh it in another way.

Every result in it is a formula over the values and importances, the same sums as in `weighing`,
so the file goes on working without Dobby. The results are stored too, for programs that only show
a file.
"""

from collections.abc import Mapping
from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from dobby.contract import Importance
from dobby.deliverables.exports.formula_results import with_results
from dobby.deliverables.exports.packages import settled

from .matter import Criterion, Matter, Value
from .weighing import NOTHING, WEIGHT, Weighed

LEVELS = {
    Importance.NONE: "not at all",
    Importance.LITTLE: "a little",
    Importance.SOME: "some",
    Importance.MUCH: "a lot",
    Importance.MOST: "most",
}
_INPUT = Font(name="Calibri", color="1F4E9E")
_HEAD = Font(name="Calibri", bold=True)
_QUIET = Font(name="Calibri", color="666666")
_MAY_CHANGE = PatternFill("solid", start_color="EEF3FA")
_LINE = Border(bottom=Side(style="thin", color="999999"))
_COUNTS, _BETTER, _LIMIT, _FIRST = 5, 6, 7, 9  # rows of the sheet Choice
_TOP = _FIRST - 1
_VALUES_FROM = 2  # first row of the sheet Values that has one


def choice_workbook(matter: Matter, sources: Mapping[int, str], moment: datetime) -> bytes:
    """`sources` are the words of the claims that values come from, by number."""
    book = Workbook()
    values = book.active
    assert isinstance(values, Worksheet)  # noqa: S101 (a new workbook has one)
    values.title = "Values"
    _write_values(values, matter, sources)
    results: dict[str, str | float] = {}
    if not matter.of_people:  # nobody is ranked, so there is nothing to weigh
        _Weighing(book.create_sheet("Choice", 0), matter).write(results)
        book.active = 0
        values.sheet_view.tabSelected = False
    held = BytesIO()
    book.save(held)
    return settled(with_results(held.getvalue(), results), moment)


def _write_values(sheet: Worksheet, matter: Matter, sources: Mapping[int, str]) -> None:
    for column, (head, width) in enumerate(
        [("Option", 26), ("What counts", 26), ("Unit", 12), ("From", 14), ("To", 14), ("Why", 80)],
        start=1,
    ):
        cell = _text(sheet, 1, column, head, _HEAD)
        cell.border = _LINE
        sheet.column_dimensions[get_column_letter(column)].width = width
    row = _VALUES_FROM
    for option in matter.options:
        for criterion, value in zip(matter.criteria, option.values, strict=True):
            _text(sheet, row, 1, option.name)
            _text(sheet, row, 2, criterion.name)
            _text(sheet, row, 3, criterion.unit)
            for column, end in ((4, value.low), (5, value.high)):
                cell = sheet.cell(row, column, _number(end))
                cell.font, cell.fill = _INPUT, _MAY_CHANGE
            why = _text(sheet, row, 6, _why(value, sources))
            why.alignment = Alignment(wrap_text=True, vertical="top")
            row += 1
    sheet.freeze_panes = "A2"


def _why(value: Value, sources: Mapping[int, str]) -> str:
    if not value.is_known:
        return "Not known"
    if value.claim is not None:
        return sources.get(value.claim, "")
    return f"Judged by Dobby: {value.reason}" if value.reason else "You said so"


class _Weighing:
    """The sheet with the importances, the options, and which is ahead of which."""

    def __init__(self, sheet: Worksheet, matter: Matter) -> None:
        self._sheet = sheet
        self._matter = matter
        self._weighed = Weighed(matter)
        self._criteria = len(matter.criteria)
        self._options = len(matter.options)
        self._last = _FIRST + self._options - 1
        self._keeps = self._criteria + 2  # columns
        self._place = self._keeps + 1
        self._leads = _FIRST + self._options + 2  # its row of names
        self._scale = self._leads + self._options + 3

    def write(self, results: dict[str, str | float]) -> None:
        self._results = results
        sheet, matter = self._sheet, self._matter
        _text(sheet, 1, 1, matter.question, Font(name="Calibri", bold=True, size=14))
        self._formula(2, 1, self._first_formula(), self._first(), _HEAD)
        _text(sheet, 3, 1, "Change the blue cells here and on the sheet Values.", _QUIET)
        for row, name in ((_COUNTS, "How much it counts"), (_BETTER, "Better"), (_LIMIT, "Limit")):
            _text(sheet, row, 1, name, _QUIET)
        for place, criterion in enumerate(matter.criteria):
            self._write_criterion(place, criterion)
        for column, name in ((self._keeps, "Keeps to the limits"), (self._place, "Result")):
            _text(sheet, _TOP, column, name, _HEAD)
        for column in range(1, self._place + 1):
            sheet.cell(_TOP, column).border = _LINE
            sheet.column_dimensions[get_column_letter(column)].width = 30 if column == 1 else 18
        for place in range(self._options):
            self._write_option(place)
        self._write_leads()
        self._write_scale()
        sheet.freeze_panes = sheet.cell(_FIRST, 2).coordinate

    def _write_criterion(self, place: int, criterion: Criterion) -> None:
        sheet, column = self._sheet, place + 2
        unit = f" ({criterion.unit})" if criterion.unit else ""
        _text(sheet, _TOP, column, f"{criterion.name}{unit}", _HEAD)
        chosen = _text(sheet, _COUNTS, column, LEVELS[criterion.importance], _INPUT)
        chosen.fill = _MAY_CHANGE
        allowed = DataValidation("list", formula1=f'"{",".join(LEVELS.values())}"')
        sheet.add_data_validation(allowed)
        allowed.add(chosen)
        _text(sheet, _BETTER, column, "more" if criterion.better == "high" else "less")
        limit = sheet.cell(_LIMIT, column, _number(criterion.limit))
        limit.font, limit.fill = _INPUT, _MAY_CHANGE

    def _write_option(self, place: int) -> None:
        option, row = self._matter.options[place], _FIRST + place
        _text(self._sheet, row, 1, option.name)
        for at, value in enumerate(option.values):
            of = _VALUES_FROM + place * self._criteria + at
            ends = f"Values!D{of}:E{of}"
            known = value.middle if value.is_known else "not known"
            self._formula(row, at + 2, f'IF(COUNT({ends})=0,"not known",AVERAGE({ends}))', known)
        self._formula(row, self._keeps, self._keeps_formula(place), self._keeps_to(place))
        ahead = f'COUNTIF({self._lead_cells(place)},">{NOTHING:.9f}")'
        standing = f'COUNTIF({_area(_FIRST, self._keeps, self._last, self._keeps)},"<>no")'
        out = f'{_place(row, self._keeps)}="no"'
        self._formula(
            row,
            self._place,
            f'IF({out},"out",IF({ahead}={standing}-1,"comes first",""))',
            self._result_of(place),
        )

    def _keeps_formula(self, place: int) -> str:
        """No, if the better end of one value is past the limit. Not known, if the worse end is."""
        surely, perhaps = [], []
        for at, criterion in enumerate(self._matter.criteria):
            of, limit = _VALUES_FROM + place * self._criteria + at, _place(_LIMIT, at + 2, True)
            ends = f"Values!D{of}:E{of}"
            best, worst, past = (
                ("MAX", "MIN", "<") if criterion.better == "high" else ("MIN", "MAX", ">")
            )
            is_set = f"COUNT({limit})=1"
            surely.append(f"AND({is_set},COUNT({ends})>0,{best}({ends}){past}{limit})")
            perhaps.append(f"AND({is_set},OR(COUNT({ends})=0,{worst}({ends}){past}{limit}))")
        return f'IF(OR({",".join(surely)}),"no",IF(OR({",".join(perhaps)}),"not known","yes"))'

    def _write_leads(self) -> None:
        """Whether the option of a row is ahead of the one of a column, and by how much."""
        sheet, top = self._sheet, self._leads
        _text(sheet, top - 1, 1, "Ahead of (more than 0), or behind", _QUIET)
        for place, option in enumerate(self._matter.options):
            _text(sheet, top, place + 2, option.name, _HEAD).border = _LINE
            _text(sheet, top + 1 + place, 1, option.name)
            for other in range(self._options):
                if other != place:
                    cell = self._formula(
                        top + 1 + place, other + 2, self._lead_formula(place, other),
                        self._lead(place, other),
                    )  # fmt: skip
                    cell.number_format = "0.00"

    def _lead_formula(self, place: int, other: int) -> str:
        one, two = _FIRST + place, _FIRST + other
        terms = []
        for at, criterion in enumerate(self._matter.criteria):
            mine, theirs = _place(one, at + 2), _place(two, at + 2)
            larger = f"MAX(ABS({mine}),ABS({theirs}))"
            better = f"{mine}-{theirs}" if criterion.better == "high" else f"{theirs}-{mine}"
            share = f"MAX(-1,MIN(1,({better})/{larger}))"
            terms.append(
                f"IF(COUNT({mine},{theirs})<2,0,IF({larger}=0,0,{share}))*{self._weight(at + 2)}"
            )
        out = f'OR({_place(one, self._keeps)}="no",{_place(two, self._keeps)}="no")'
        return f'IF({out},"",{"+".join(terms)})'

    def _weight(self, column: int) -> str:
        names = _area(self._scale, 1, self._scale + len(LEVELS) - 1, 1)
        weights = _area(self._scale, 2, self._scale + len(LEVELS) - 1, 2)
        return f"INDEX({weights},MATCH({_place(_COUNTS, column, True)},{names},0))"

    def _write_scale(self) -> None:
        _text(self._sheet, self._scale - 1, 1, "How often a difference counts", _QUIET)
        for at, (level, name) in enumerate(LEVELS.items()):
            _text(self._sheet, self._scale + at, 1, name)
            self._sheet.cell(self._scale + at, 2, WEIGHT[level])

    def _lead_cells(self, place: int) -> str:
        row = self._leads + 1 + place
        return _area(row, 2, row, self._options + 1)

    def _first_formula(self) -> str:
        names = _area(_FIRST, 1, self._last, 1)
        places = _area(_FIRST, self._place, self._last, self._place)
        return (
            f'IFERROR(INDEX({names},MATCH("comes first",{places},0))&" comes first",'
            '"Nothing comes first")'
        )

    # --- The same, worked out here ------------------------------------------------

    def _first(self) -> str:
        winner = self._weighed.winner
        return f"{winner.name} comes first" if winner else "Nothing comes first"

    def _keeps_to(self, place: int) -> str:
        option = self._matter.options[place]
        if self._weighed.breaks(option):
            return "no"
        return "not known" if self._weighed.may_break(option) else "yes"

    def _result_of(self, place: int) -> str:
        option = self._matter.options[place]
        if self._weighed.breaks(option):
            return "out"
        return "comes first" if option is self._weighed.winner else ""

    def _lead(self, place: int, other: int) -> str | float:
        one, two = self._matter.options[place], self._matter.options[other]
        if self._weighed.breaks(one) or self._weighed.breaks(two):
            return ""
        return self._weighed.lead(one, two).likely

    def _formula(
        self, row: int, column: int, formula: str, result: str | float, font: Font | None = None
    ) -> Cell:
        cell = self._sheet.cell(row, column, f"={formula}")
        cell.font = font or Font(name="Calibri")
        self._results[f"{self._sheet.title}!{cell.coordinate}"] = result
        return cell


def _text(sheet: Worksheet, row: int, column: int, words: str, font: Font | None = None) -> Cell:
    """Words stay words, also when a name begins like a formula. Characters that no workbook takes
    are left out: a source may hold some."""
    words = ILLEGAL_CHARACTERS_RE.sub(" ", words)
    cell: Any = sheet.cell(row, column, words)
    if words:
        cell.data_type = "s"
    cell.font = font or Font(name="Calibri")
    return cell


def _number(value: float | None) -> float | int | None:
    return int(value) if value is not None and value.is_integer() else value


def _place(row: int, column: int, fixed: bool = False) -> str:
    letter, mark = get_column_letter(column), "$" if fixed else ""
    return f"{mark}{letter}{mark}{row}"


def _area(top: int, left: int, bottom: int, right: int) -> str:
    return f"{_place(top, left, True)}:{_place(bottom, right, True)}"
