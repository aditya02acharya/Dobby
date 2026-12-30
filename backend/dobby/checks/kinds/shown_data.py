"""Numbers in a chart or table that rests on one source note for all of it.

A sentence is held against the passage it cites. A chart has dozens of numbers and one note, so
each number is looked for in everything that the note leads to. This finds digits that were
swapped while they were typed off, and values that nobody gave.
"""

from bisect import bisect_left
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations, permutations

from dobby.checks.words import listed, quoted
from dobby.deliverables.exports.markup import data_blocks
from dobby.evidence.figures import Figure, figures, spelled_figures
from dobby.evidence.marks import markers, noted_tables

from .arithmetic import figures_worked_out

_SCALES = [Decimal(10) ** power for power in (0, 3, 6, 9)]  # "in thousands", as headings say
_MOST_COMPARED = 100  # numbers; among more, each compared with each other, chance finds a match


@dataclass(frozen=True)
class NotedData:
    title: str
    rows: list[list[str]]  # without the heading
    claim_numbers: list[int]
    unit: str = ""

    @property
    def label(self) -> str:
        return f"The chart {quoted(self.title, most=80)}" if self.title else "A table"


def noted_data(text: str) -> list[NotedData]:
    """What is shown with a source note that cites something."""
    found = [
        NotedData(block.title, block.rows[1:], markers(block.source), block.unit)
        for block in data_blocks(text)
    ]
    found += [
        NotedData("", [list(row.values()) for row in table.rows[1:]], table.claim_numbers)
        for table in noted_tables(text)
    ]
    return [each for each in found if each.claim_numbers]


def strangers(data: NotedData, sources: str, text: str) -> list[str]:
    """One sentence about the numbers that are in none of the sources, if there are any.

    Sums and differences of a row or column, shares, and what the text works out are not strange.
    """
    known = [*figures(sources), *spelled_figures(sources), *figures_worked_out(text)]
    given = _Numbers(value for each in known for value in each.values | each.bare)
    shown = [[_single(cell) for cell in row[1:]] for row in data.rows]  # the first names the row
    unknown = [
        (row, column, figure)
        for row, cells in enumerate(shown)
        for column, figure in enumerate(cells)
        if figure and not _is_given(figure, given)
    ]
    shares = _shares([each for cells in shown for each in cells if each])
    strange = [
        figure.text
        for row, column, figure in unknown
        if not _adds_up(figure, _others(shown[row], column))
        and not _adds_up(figure, _others([_at(cells, column) for cells in shown], row))
        and not ((figure.unit or data.unit) == "%" and shares.include(figure))
    ]
    if not strange:
        return []
    return [
        f"{data.label} shows {listed(dict.fromkeys(strange))}, which nothing that its source note "
        "cites gives. Correct what was copied wrongly. Record what was worked out as a "
        "calculation, and cite that in the note too."
    ]


class _Numbers:
    """Many numbers, in which one is found quickly: a source can have a hundred thousand."""

    def __init__(self, values: Iterable[Decimal]) -> None:
        self._sorted = sorted(values)

    def include(self, figure: Figure) -> bool:
        """As it is written, or with more digits."""
        return any(self.has(value) or self.has_longer(value) for value in figure.values)

    def has(self, value: Decimal) -> bool:
        at = bisect_left(self._sorted, value)
        return at < len(self._sorted) and self._sorted[at] == value

    def has_longer(self, value: Decimal) -> bool:
        """Whether one of them is this after rounding: 1,234,567 for 1.2 million."""
        if not value:
            return False
        half = Decimal((0, (5,), int(value.normalize().as_tuple().exponent) - 1))
        at = bisect_left(self._sorted, value - half)
        return at < len(self._sorted) and self._sorted[at] < value + half


def _single(cell: str) -> Figure | None:
    """The number in a cell that holds one number and not a sentence."""
    found = figures(cell)
    return found[0] if len(found) == 1 else None


def _is_given(figure: Figure, given: _Numbers) -> bool:
    """A rounded one needs two digits that say something, or chance would find it anywhere."""
    return any(
        given.has(value * scale)
        or (len(value.normalize().as_tuple().digits) > 1 and given.has_longer(value * scale))
        for value in figure.values | figure.bare
        for scale in _SCALES
    )


def _others(cells: Sequence[Figure | None], besides: int) -> list[Figure]:
    return [each for at, each in enumerate(cells) if at != besides and each]


def _at(cells: Sequence[Figure | None], column: int) -> Figure | None:
    return cells[column] if column < len(cells) else None


def _adds_up(figure: Figure, others: list[Figure]) -> bool:
    if len(others) < 2:
        return False
    values = [_signed(each) for each in others]
    total = abs(sum(values, Decimal(0)))
    results = {total, total / len(values)}
    if len(values) <= _MOST_COMPARED:
        results |= {abs(one - other) for one, other in combinations(values, 2)}
    return _Numbers(results).include(figure)


def _signed(figure: Figure) -> Decimal:
    value = min(figure.values)
    return -value if figure.negative else value


def _shares(every: list[Figure]) -> _Numbers:
    """Each number as a percentage of each other one, and how much it is above or below it."""
    if len(every) > _MOST_COMPARED:
        return _Numbers([])
    pairs = permutations({min(each.values) for each in every}, 2)
    shares = [100 * one / other for one, other in pairs if other]
    return _Numbers([*shares, *(abs(share - 100) for share in shares)])
