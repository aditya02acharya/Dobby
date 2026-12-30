"""Numbers in charts and tables, against what their source note cites."""

import random
import time

import pytest

from dobby.checks.kinds.shown_data import noted_data, strangers
from dobby.contract import CheckStatus

from .world import World

REPORT = "In September 2026 Harrow Lane ran 41 buses and parked 16. Elm Street ran 63 and parked 0."
CHART = """The depots differ.

```chart
type: column
title: Electric buses by depot
unit: buses
source: Fleet report [^c1]
Depot, In service, Parked
Harrow Lane, {first}, 16
Elm Street, 63, 0
```
"""
TABLE = """| Depot | In service | Parked | Together | Share |
|---|---|---|---|---|
| Harrow Lane | {first} | 16 | 57 | 71.9 % |
| Elm Street | 63 | 0 | 63 | 100 % |
| Total | 104 | 16 | 120 | |

Source: Fleet report [^c1]
"""


def _strange(text: str, sources: str = REPORT) -> list[str]:
    return [each for data in noted_data(text) for each in strangers(data, sources, text)]


@pytest.mark.parametrize("text", [CHART, TABLE])
def test_numbers_of_the_source_and_what_adds_up_are_known(text: str) -> None:
    assert _strange(text.format(first=41)) == []


@pytest.mark.parametrize("text", [CHART, TABLE])
def test_swapped_digits_are_found(text: str) -> None:
    [problem] = _strange(text.format(first=14))
    assert "14" in problem


def test_thousands_and_rounded_values_are_the_same_numbers() -> None:
    table = "| Year | Costs (€ thousand) |\n|---|---|\n| 2026 | {} |\n\nSource: accounts [^c1]\n"
    accounts = "Costs in 2026 were €412,300."
    assert _strange(table.format("412.3"), accounts) == []
    assert _strange(table.format("412"), accounts) == []
    assert _strange(table.format("421"), accounts) != []


def test_a_number_that_the_source_writes_as_a_word() -> None:
    table = "| Depot | Parked |\n|---|---|\n| North | {} |\n\nSource: report [^c1]\n"
    assert _strange(table.format("3"), "North parked three buses.") == []
    assert _strange(table.format("4"), "North parked three buses.") != []


def test_a_long_source_does_not_hold_up_the_worker() -> None:
    """A hundred cells against forty thousand figures took half a minute."""
    chance = random.Random(1)
    source = " ".join(f"{chance.uniform(1, 1e6):.2f} units" for _ in range(40_000))
    cells = [[f"{chance.uniform(1, 1e6):.3f}" for _ in range(3)] for _ in range(33)]
    rows = "".join(f"| row | {' | '.join(row)} |\n" for row in cells)
    table = f"| A | B | C | D |\n|---|---|---|---|\n{rows}\nSource: list [^c1]\n"
    started = time.process_time()
    assert _strange(table, source) != []
    assert time.process_time() - started < 10


def test_a_row_with_its_own_citation_is_left_to_the_check_of_statements() -> None:
    table = "| A | B |\n|---|---|\n| North | 7 [^c2] |\n| South | 8 |\n\nSource: list [^c1]\n"
    [problem] = _strange(table, "nothing in digits")
    assert "8" in problem
    assert "7" not in problem


def test_a_table_without_a_citation_in_its_note_is_not_looked_at_here() -> None:
    assert noted_data("| A | B |\n|---|---|\n| North | 7 |\n\nSource: our list\n") == []


async def test_a_chart_that_differs_from_its_source_fails(world: World) -> None:
    await world.job(clauses=["Compares the depots"])
    source = await world.source(REPORT)
    await world.claim("Harrow Lane ran 41 buses.", source, "Harrow Lane ran 41 buses")
    await world.deliver(CHART.format(first=41))
    assert (await world.run())["figures_match_sources"].status == CheckStatus.PASSED
    await world.deliver(CHART.format(first=14))
    check = (await world.run())["figures_match_sources"]
    assert check.status == CheckStatus.FAILED
    assert "The chart “Electric buses by depot” shows 14" in check.summary
