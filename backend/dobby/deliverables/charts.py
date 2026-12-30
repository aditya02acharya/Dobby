"""Charts and tables that an agent writes as data inside Markdown.

    ```chart
    type: column
    title: Electric buses by depot, September 2026
    unit: buses
    source: [^c3]
    Depot, In service, Parked
    Harrow Lane, 41, 16
    Elm Street, 63, 0
    ```

Exports draw them as real charts that the recipient can edit, so the numbers stay numbers.
"""

import csv
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum

from dobby.core.errors import Invalid

SETTING = re.compile(r"\s*(type|title|unit|source|note)\s*:\s*(.*)", re.IGNORECASE)
_NUMBER = re.compile(r"\d[\d\s,.\u00a0\u202f']*")
_CURRENCY = r"\s*(?:[A-Z]{3}|[^\w\s(]{1,2})?\s*"
_MINUS = re.compile(rf"[-−–—]{_CURRENCY}$")  # people and programs write all four
_BRACKET = re.compile(rf"{_CURRENCY}\({_CURRENCY}")  # as accountants write what is below zero
# A range, a minus at the end, a power of ten, a fraction or a time.
_GOES_ON = re.compile(r"\s*[-−–—]\s*(\d|$)|[eE][-−+]?\d|\s*[/:]\s*\d")
_DECIMAL_COMMA = re.compile(r"^0+,|,(?!\d{3}(?!\d))[^,]*$")
_MOST_SERIES = 6
_MOST_POINTS = 60


class ChartType(StrEnum):
    COLUMN = "column"  # upright, for time and for a few categories
    BAR = "bar"  # lying down, for long names and rankings
    LINE = "line"
    AREA = "area"
    PIE = "pie"


@dataclass(frozen=True)
class Series:
    name: str
    values: list[float | None]


@dataclass(frozen=True)
class Chart:
    type: ChartType
    title: str
    categories: list[str]
    series: list[Series]
    unit: str = ""
    source: str = ""  # words under the chart, with its citation markers
    category_name: str = ""
    decimals: int = 0  # as many as the data shows

    @property
    def rows(self) -> list[list[str]]:
        """The same data as a table, header first, for readers who cannot see the chart."""
        head = [self.category_name, *(series.name for series in self.series)]
        return [
            head,
            *(
                [category, *(self._shown(series.values[index]) for series in self.series)]
                for index, category in enumerate(self.categories)
            ),
        ]

    def _shown(self, value: float | None) -> str:
        return "" if value is None else f"{value:,.{self.decimals}f}"


@dataclass
class _Draft:
    settings: dict[str, str] = field(default_factory=dict)
    lines: list[str] = field(default_factory=list)


def parse_chart(text: str) -> Chart:
    """Raises `Invalid` with what to correct."""
    draft = _split(text)
    rows = list(_csv(draft.lines))
    if len(rows) < 2:
        raise Invalid(
            "A chart needs a heading line and at least one line of data, separated by commas, such "
            "as “Depot, Buses” and then “Harrow Lane, 41”."
        )
    head, *body = rows
    if len(head) < 2:
        raise Invalid("A chart needs at least two columns: a name and a number.")
    for number, row in enumerate(body, start=1):
        if len(row) != len(head):
            raise Invalid(
                f"Line {number} of the chart data has {len(row)} values and the heading has "
                f"{len(head)}. Put quotation marks around a value that contains a comma."
            )
    if len(head) - 1 > _MOST_SERIES or len(body) > _MOST_POINTS:
        raise Invalid(
            f"A chart with {len(head) - 1} series and {len(body)} points cannot be read. Show at "
            f"most {_MOST_SERIES} series and {_MOST_POINTS} points, or use a table."
        )
    kind = draft.settings.get("type", "column").strip().lower()
    if kind not in set(ChartType):
        raise Invalid(f"There is no chart type “{kind}”. Use one of: {', '.join(ChartType)}.")
    if kind == ChartType.PIE and len(head) > 2:
        raise Invalid("A pie chart shows one series. Use a column or bar chart for several.")
    series = [
        Series(name, [_number(row[column], number) for number, row in enumerate(body, start=1)])
        for column, name in enumerate(head[1:], start=1)
    ]
    return Chart(
        type=ChartType(kind),
        title=draft.settings.get("title", ""),
        categories=[row[0] for row in body],
        series=series,
        unit=draft.settings.get("unit", ""),
        source=draft.settings.get("source", "") or draft.settings.get("note", ""),
        category_name=head[0],
        decimals=max((_decimals(cell) for row in body for cell in row[1:]), default=0),
    )


def parse_table(text: str) -> tuple[list[list[str]], str]:
    """The rows of a ```table block, header first, and the words for its source note."""
    draft = _split(text)
    rows = list(_csv(draft.lines))
    if not rows:
        raise Invalid("The table has no rows. Write one line for each, separated by commas.")
    width = max(len(row) for row in rows)
    rows = [row + [""] * (width - len(row)) for row in rows]
    return rows, draft.settings.get("source", "")


def _split(text: str) -> _Draft:
    """Settings come first. The data starts at the first line that is not one."""
    draft = _Draft()
    for line in text.strip().splitlines():
        setting = SETTING.fullmatch(line) if not draft.lines else None
        if setting:
            draft.settings[setting[1].lower()] = setting[2].strip()
        elif line.strip():
            draft.lines.append(line)
    return draft


def _csv(lines: list[str]) -> Iterator[list[str]]:
    for row in csv.reader(lines, skipinitialspace=True):
        yield [cell.strip() for cell in row]


def _number(cell: str, line: int) -> float | None:
    if cell in {"", "-", "–", "—", "n/a", "N/A"}:
        return None
    match = _NUMBER.search(cell)
    if match is None:
        raise Invalid(f"“{cell}” in line {line} of the chart data is not a number.")
    unclear = Invalid(
        f"“{cell}” in line {line} of the chart data cannot be read. Write it like 1234.5 or -5."
    )
    before, after = cell[: match.start()], cell[match.end() :]
    minus, in_brackets = _MINUS.search(before), "(" in before
    if in_brackets:
        opening = before[: minus.start()] if minus else before
        if ")" not in after or not _BRACKET.fullmatch(opening):
            raise unclear
    digits = match.group().rstrip(" ,")
    if _GOES_ON.match(after) or _DECIMAL_COMMA.search(digits):
        raise unclear
    try:
        size = float(re.sub(r"[\s\u00a0\u202f',]", "", digits))
    except ValueError as error:
        raise unclear from error
    return -size if minus or in_brackets else size


def _decimals(cell: str) -> int:
    match = re.search(r"\.(\d+)", cell)
    return min(len(match[1]), 3) if match else 0
