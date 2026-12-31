"""What a person reads about a gap: one plain sentence on what is wrong, and one on what to do."""

import re

import pytest

from dobby.checks.catalogue import REGISTRY
from dobby.checks.gap_words import GAP_WORDS
from dobby.checks.plainly import as_shown, plainly
from dobby.contract import DeliverableKind, Gap, Outcome

from .reviewer import ScriptedReviewer
from .world import World, workbook

_NOT_FOR_A_PERSON = re.compile(r"\bclaims?\b|\bclauses?\b|did not pass|\[\^c|\w!\$?[A-Z]+\d|\{")


def test_every_check_has_words_for_a_person() -> None:
    assert {check.key for check in REGISTRY} == set(GAP_WORDS)
    for check in REGISTRY:
        words = GAP_WORDS[check.key]
        said = f"{words.wrong} {words.whether} {words.to_do}".replace("{it}", "")
        assert not _NOT_FOR_A_PERSON.search(said.replace("{finding}", "")), check.key
        assert check.name not in said
        assert words.to_do.endswith(".")
        assert not words.whether.endswith(".")


@pytest.mark.parametrize(
    ("finding", "comma", "words"),
    [
        (
            "Kosten!C12 is labelled a total and shows 84533.3. More follows.",
            True,
            "C12 on the sheet “Kosten” is labelled a total and shows 84.533,30.",
        ),
        ("'Run costs'!B2:B9 is mixed", False, "B2 to B9 on the sheet “Run costs” is mixed."),
        ("Claim 3 rests on clause 4.[^c3]", False, "Statement 3 rests on line 4."),
        ("It says “It rose. It fell.” there.", False, "It says “It rose. It fell.” there."),
        ("It names Dr. Weber, and the contract was signed by Dr. Müller. More follows.", False,
         "It names Dr. Weber, and the contract was signed by Dr. Müller."),
        ("The sum of all depots is 1234.567 and not 1234.571.", False,
         "The sum of all depots is 1,234.567 and not 1,234.571."),
        ("It shows 84533.299999999996.", False, "It shows 84,533.30."),
        ("The source has other words than “It cost 1234.5 euros in A!B2”.", True,
         "The source has other words than “It cost 1234.5 euros in A!B2”."),
        ("It's in 'Bob''s costs'!C3 now.", False, "It's in C3 on the sheet “Bob's costs” now."),
        ("Der Preis inkl. Montage fehlt.", True, "Der Preis inkl. Montage fehlt."),
        ("The insurance claim is not named.", False, "The insurance claim is not named."),
        ("Version 2024.12 of it is old.", False, "Version 2024.12 of it is old."),
        ("", False, ""),
    ],
)  # fmt: skip
def test_a_finding_in_plain_words(finding: str, comma: bool, words: str) -> None:
    assert plainly(finding, comma=comma) == words


@pytest.mark.parametrize(
    ("value", "number_format", "comma", "shown"),
    [
        (84533.3, "#,##0.00", True, "84.533,30"),
        (84533.3, '#,##0.00 "€"', False, "84,533.30"),
        (84533.3, "General", True, "84533,3"),
        (84533.3, "0", False, "84533"),
        (1234567.5, "#,##0.##", False, "1,234,567.5"),
        (12, "#,##0.##", False, "12"),
        (0.995, "0.0%", True, "99,5%"),
        (1500000, '#,##0.0,, "Mio."', False, "1500000"),
    ],
)
def test_a_figure_as_its_cell_shows_it(
    value: float, number_format: str, comma: bool, shown: str
) -> None:
    assert as_shown(value, number_format, comma=comma) == shown


def _of(outcome: Outcome, name: str) -> Gap:
    return next(gap for gap in outcome.gaps if f"“{name}”" in gap.finding)


async def test_a_wrong_total_is_told_as_the_sheet_shows_it(lab: World) -> None:
    await lab.job("Rechne die Kosten der Heizung für das Haus aus.", ["Die Kosten sind summiert"])
    cells = {"A1": "Posten", "B1": "Betrag", "A2": "Gerät", "B2": 80000.0}
    cells |= {"A3": "Montage", "B3": 4353.3, "A4": "Summe", "B4": 84533.3}
    data = workbook(cells, {f"B{row}": "#,##0.00" for row in (2, 3, 4)})
    await lab.deliver(data, kind=DeliverableKind.SPREADSHEET, filename="kosten.xlsx")
    gap = _of(await lab.decide(), "Totals add up")
    assert gap.text == (
        "The total in B4 on the sheet “Costs” shows 84.533,30, and its figures come to 84.353,30."
    )
    assert gap.to_do == "Tell Dobby to correct the total, or accept it."
    assert "Costs!B4" in gap.finding
    assert "84533.3" in gap.finding


async def test_a_total_whose_cell_hides_the_difference_shows_two_figures(lab: World) -> None:
    await lab.job("Work out the costs of the depot for me.", ["The costs are added up"])
    cells = {"A1": "Item", "B1": "Cost", "A2": "Bus", "B2": 80.2, "A3": "Lift", "B3": 40.2}
    data = workbook(cells | {"A4": "Total", "B4": 120.0}, {"B4": "0"})
    await lab.deliver(data, kind=DeliverableKind.SPREADSHEET, filename="costs.xlsx")
    gap = _of(await lab.decide(), "Totals add up")
    assert gap.text.endswith("shows 120, and its figures come to 120.4.")


async def test_what_could_not_be_checked_says_so_once_and_plainly(
    world: World, reviewer: ScriptedReviewer
) -> None:
    """`world` has no sandbox."""
    await world.job(clauses=["Names one supplier"])
    await world.deliver("# Offer\n\nWe recommend the first supplier.\n")
    await world.deliver("# Annex\n\nIts price is lower than the others.\n", filename="annex.md")
    outcome = await world.decide()
    gap = _of(outcome, "Every page was reopened")
    assert gap.text == "Nobody could check whether every page of “Report” can be read."
    assert gap.to_do == "Check it again."
    for each in outcome.gaps:
        assert not _NOT_FOR_A_PERSON.search(each.text + each.to_do), each.text
        assert each.to_do, each.text
