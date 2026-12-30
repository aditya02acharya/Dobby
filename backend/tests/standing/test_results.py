from datetime import date

import pytest

from dobby.contract import JobStatus
from dobby.standing import results
from dobby.standing.results import Result, difference

YESTERDAY, TODAY = date(2026, 12, 29), date(2026, 12, 30)

REPORT = """# Fares to the north

As of 29 December 2026, the cheapest ticket costs 41 euros [^c1]. Two new routes are planned for
March 2027 [^c2].

| City | Price |
|---|---|
| Oslo | 41 |
| Umea | 39 |
"""


def yesterday(text: str = REPORT, **changes) -> Result:
    return Result(JobStatus.COMPLETE, YESTERDAY, texts=[text], **changes)


def today(text: str = REPORT, **changes) -> Result:
    return Result(JobStatus.COMPLETE, TODAY, texts=[text], **changes)


def test_the_same_findings_in_other_words_and_order_are_no_news():
    reworded = """# Northern fares

Two new routes are planned for March 2027 [^c4]. The cheapest ticket costs 41 euros, as of
30 December 2026 [^c9].

| Town | Price |
|---|---|
| Umea | 39 |
| Oslo | 41 |
"""
    assert difference(yesterday(), today(reworded)) == ""


@pytest.mark.parametrize(
    ("old", "new", "told"),
    [
        ("41 euros", "42 euros", "42 euros"),
        ("are planned", "are not planned", "not planned"),
        ("| Umea | 39 |", "| Umea | 38 |", "Umea | 38"),
        ("March 2027", "April 2027", "April 2027"),
    ],
)
def test_one_changed_detail_is_news_however_alike_the_rest_is(old, new, told):
    assert told in difference(yesterday(), today(REPORT.replace(old, new)))


def test_something_that_is_gone_is_news():
    without = REPORT.replace("| Umea | 39 |\n", "")
    assert "Gone: “Umea | 39”" in difference(yesterday(), today(without))


def test_recorded_facts_are_compared_by_value():
    before = yesterday(facts={"lowest price": "41 EUR", "routes": "2"})
    after = today(facts={"lowest price": "38 EUR", "carriers": "5"})
    told = difference(before, after)
    assert "lowest price went from 41 EUR to 38 EUR." in told
    assert "New: carriers is 5." in told
    assert "routes is no longer reported." in told


def test_a_run_that_recorded_no_facts_does_not_make_them_disappear():
    assert difference(yesterday(facts={"lowest price": "41 EUR"}), today()) == ""


def test_a_run_that_ends_differently_is_news():
    blocked = Result(JobStatus.BLOCKED, TODAY, headline="The site asks for a password.")
    told = difference(yesterday(), blocked)
    assert "blocked" in told
    assert "The site asks for a password." in told


def test_many_changes_are_counted_rather_than_listed():
    many = REPORT + "\n".join(f"Carrier {n} started flying to place {n}.\n" for n in range(9))
    assert "And 6 more." in difference(yesterday(), today(many))


def test_an_amount_written_differently_is_the_same_fact():
    before, after = {"price": "1,200 EUR"}, {"cheapest fare": "1200 euros"}
    assert difference(yesterday(facts=before), today(facts=after)) == ""
    changed = difference(yesterday(facts=before), today(facts={"price": "1200 USD"}))
    assert "from 1,200 EUR to 1200 USD" in changed


def test_only_so_many_passages_are_looked_for_in_other_words(monkeypatch):
    """Two long reports that share nothing would otherwise take a minute to compare."""
    looks = []

    def look(words: str, known: list[str]) -> bool:
        looks.append(words)
        return False

    monkeypatch.setattr(results, "_is_among", look)
    old, new = (
        "\n\n".join(f"The {word} number {n} stops in Oslo." for n in range(1500))
        for word in ("ferry", "bus")
    )
    assert "And 2997 more." in difference(yesterday(old), today(new))
    assert len(looks) == 1000
