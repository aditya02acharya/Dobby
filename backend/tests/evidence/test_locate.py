"""Finding a quote, and never letting a loose match hide a difference that matters."""

import threading
import time

import pytest

from dobby.contract import Located
from dobby.evidence.guards import (
    claim_warnings,
    figure_warnings,
    quote_warnings,
    surrounding_warnings,
)
from dobby.evidence.locate import Match, SearchableText, locate

SOURCE = (
    "Revenue grew by 4.2 % to €1,250 million in 2025.\n\n"
    "The regu-\nlator “may” approve the merger on 3 March 2026, but the board has not agreed.\n"
    "Patients took 40 mg a day for twelve weeks. "
)


@pytest.mark.parametrize(
    ("quote", "located"),
    [
        ("Revenue grew by 4.2 % to €1,250 million in 2025.", Located.EXACT),
        ("revenue grew  by 4.2\u00a0%", Located.NORMALISED),
        ('The regulator "may" approve the merger', Located.NORMALISED),
        ("The regulator may well approve the merger on 3 March 2026", Located.NEAR),
        ("Revenue fell sharply in every region last year", Located.NOT_FOUND),
        ("Revenue grew by 4.2 % … in 2025.", Located.NORMALISED),
    ],
)
def test_how_a_quote_is_found(quote: str, located: Located) -> None:
    match = locate(SearchableText(SOURCE), quote)

    assert match.located is located


def test_offsets_point_at_the_words_of_the_source() -> None:
    match = locate(SearchableText(SOURCE), 'The regulator "may" approve')

    assert SOURCE[match.start : match.end] == "The regu-\nlator “may” approve"


def test_a_number_is_not_found_inside_a_longer_one() -> None:
    match = locate(SearchableText("It sold 41,250 units."), "1,250 units.")

    assert match.located is not Located.EXACT


def test_part_of_a_text_in_another_script_is_found() -> None:
    match = locate(SearchableText("市議会は2026年に120台を購入した。"), "120台を購入した")

    assert match.located is Located.EXACT


@pytest.mark.parametrize(
    ("quoted", "passage", "named"),
    [
        ("grew by 4.3 %", "grew by 4.2 %", "4.3"),
        ("grew by 4.2 %", "grew by -4.2 %", "-4.2"),
        ("lost $5 a day", "lost \u2212$5 a day", "\u2212$5"),
        ("thirty of the sixty wards", "twenty of the sixty wards", "twenty"),
        ("took 40 g a day", "took 40 mg a day", "g"),
        ("on 4 March 2026", "on 3 March 2026", "4 March"),
        ("the board has agreed", "the board has not agreed", "not"),
        ("will approve the merger", "may approve the merger", "may"),
    ],
)
def test_a_near_match_reports_every_difference_that_matters(
    quoted: str, passage: str, named: str
) -> None:
    warnings = " ".join(quote_warnings(quoted, passage))

    assert named in warnings


def test_the_same_words_give_no_warning() -> None:
    assert quote_warnings("grew by 4.2 % in 2025", "grew by 4.2 % in 2025") == []
    assert claim_warnings("Revenue rose 4.2 percent in 2025", "Revenue grew by 4.2 % in 2025") == []


def test_a_claim_without_the_hedge_of_its_source_is_named() -> None:
    [warning] = claim_warnings("The regulator approved the merger", "The regulator may approve it")

    assert "may" in warning


def test_a_figure_no_passage_has_is_named() -> None:
    [warning] = figure_warnings(
        "Revenue rose to 1,350 million", ["Revenue grew to 1,250 million"], ""
    )

    assert "1,350" in warning


@pytest.mark.parametrize(
    ("claim", "passage", "begins"),
    [
        ("Margins were 5 %", "Margins were -5 %", "Direction differs"),
        ("The loss was 5 million", "Result: -5 million", ""),
        ("Output fell by 5 %", "Output: -5 %", ""),
        ("Revenue was $5 billion", "Revenue was $5 million", "Number differs"),
        ("Revenue was $5 billion", "Revenue was $5", "Scale not shown"),
        ("Up to 20 % use it", "Some 10-20 % use it", ""),
        ("Twelve buses are parked", "20 buses are parked", "Not in the passage"),
        ("Twelve buses are parked", "12 buses are parked", ""),
        ("The two sides sold 12 buses", "12 buses were sold", ""),
    ],
)
def test_what_a_claim_changes_about_a_figure(claim: str, passage: str, begins: str) -> None:
    warnings = figure_warnings(claim, [passage]) + claim_warnings(claim, passage, settled=False)

    assert [warning.split(":")[0] for warning in warnings] == ([begins] if begins else [])


@pytest.mark.parametrize(
    ("before", "after", "word"),
    [
        ("Ministers agree. It is not the case that ", " in May.", "not"),
        ("It is possible that ", ".", "possibl"),
        ("", ", unless the audit fails.", "unless"),
        ("The audit has not begun. Even so, ", ".", ""),
    ],
)
def test_words_cut_off_a_quote_that_turn_it_round(before: str, after: str, word: str) -> None:
    warnings = surrounding_warnings(before, "profits rose", after)

    assert bool(warnings) == bool(word)
    assert word in "".join(warnings)


def test_an_elided_quote_may_leave_figures_out_but_not_change_them() -> None:
    source = SearchableText("Of the 120 buses delivered, 104 were in service. Sixteen were not.")

    assert quote_warnings("104 … not", source.text, elided=True) == []
    assert quote_warnings("105 … not", source.text, elided=True) != []


def test_a_near_match_in_a_long_source_does_not_stop_the_process() -> None:
    """Other threads only run between two comparisons, so none may take long."""
    words = "The depot at the harbour was opened again after the storm of that winter. "
    text = SearchableText(
        words * 60_000 + "The regulator may approve the merger in March. " + words
    )
    longest, last = 0.0, time.monotonic()
    done = threading.Event()

    def search() -> None:
        found.append(locate(text, "The regulator may well approve the merger in March"))
        done.set()

    found: list[Match] = []
    threading.Thread(target=search).start()
    while not done.wait(0.01):
        longest, last = max(longest, time.monotonic() - last), time.monotonic()

    assert found[0].located is Located.NEAR
    assert text.text[found[0].start : found[0].end].startswith("The regulator may approve")
    assert longest < 2
