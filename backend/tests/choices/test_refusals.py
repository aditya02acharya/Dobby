"""What may count about a person, and which questions are about persons."""

import pytest

from dobby.choices.refusals import (
    refuse_protected,
    refuse_ranking_of_people,
    refuse_without_zero,
)
from dobby.core.errors import Invalid
from tests.support.choosing import criterion, value


@pytest.mark.parametrize(
    "name", ["age", "small children", "Alter", "years old", "health", "pregnancy leave", "accent"]
)
def test_who_somebody_is_never_counts(name: str) -> None:
    with pytest.raises(Invalid):
        refuse_protected(criterion(name), of_people=True)


@pytest.mark.parametrize(
    "name",
    [
        "healthcare experience",
        "childcare training",
        "agency experience",
        "kind of contract",
        "illustration skills",
    ],
)
def test_what_somebody_can_do_may_count(name: str) -> None:
    refuse_protected(criterion(name), of_people=True)


@pytest.mark.parametrize("name", ["disability access", "pregnancy cover", "age", "origin"])
def test_a_thing_may_have_these(name: str) -> None:
    refuse_protected(criterion(name), of_people=False)


@pytest.mark.parametrize(
    "question",
    [
        "Which applicant should we hire?",
        "Which of the three candidates?",
        "Which of the last two tenants should get the flat?",
        "Welchen Bewerber sollen wir nehmen?",
    ],
)
def test_persons_are_not_weighed_as_things(question: str) -> None:
    with pytest.raises(Invalid, match="Set people to true"):
        refuse_ranking_of_people(question, of_people=False)
    refuse_ranking_of_people(question, of_people=True)


@pytest.mark.parametrize(
    "question",
    [
        "Which of the database candidates should we take?",
        "Which tenant portal should we use?",
        "Which employee benefits provider should we take?",
        "Whom of the three roofers should we take?",
    ],
)
def test_things_are_not_taken_for_persons(question: str) -> None:
    refuse_ranking_of_people(question, of_people=False)


@pytest.mark.parametrize(
    ("name", "unit", "values"),
    [
        (
            "delivery",
            "weeks",
            {20: "Kranz delivers in week 20.", 26: "Brandt can come in week 26."},
        ),
        ("Liefertermin", "", {20: "Lieferung in KW 20", 26: "Lieferung in KW 26"}),
        ("calendar week", "", {20: "20", 26: "26"}),
        ("opening", "", {8: "Opens at 8:00.", 9: "Opens at 9 am."}),
        ("Beginn", "Uhr", {8: "8", 14: "14"}),
        ("starts", "", {9.5: "Starts at 9:30.", 8: "Starts at 8 am Monday."}),
        ("delivery week", "", {20: "20", 26: "26"}),
        ("Lieferung", "KW", {20: "Lieferung KW 20/2027", 26: "KW 26"}),
        ("year built", "", {1990: "Built in 1990", 2020: "Built in 2020"}),
    ],
)
def test_what_counts_from_no_zero_gives_no_shares(name: str, unit: str, values) -> None:
    with pytest.raises(Invalid, match="as shares"):
        refuse_without_zero(criterion(name, unit=unit), [(value(v), w) for v, w in values.items()])


@pytest.mark.parametrize(
    ("name", "unit", "values"),
    [
        ("delivery time", "weeks", {8: "Brandt delivers in 8 weeks.", 14: "It takes 14 weeks."}),
        ("delivery", "weeks", {6: "Comes in week 6 after the order.", 9: "In week 9 from then."}),
        ("hours a week", "hours", {20: "20 hours a week", 26: "26 per week"}),
        ("price", "€", {20: "20 € in week 26", 26: "26 € in week 20"}),
        ("power", "kW", {11: "It charges with 11 kW.", 22: "It charges with 22 kW."}),
        ("Leistung", "KW", {11: "11 KW", 22: "22 KW"}),
        ("phases", "", {3: "Charges with 11 KW 3 phases", 1: "1 phase"}),
        ("monthly price", "£", {300: "It costs £300 pm.", 12: "It costs £12 pm."}),
        ("places", "", {5: "5 am Standort Berlin", 3: "3 am Standort Bonn"}),
        ("hours", "hours", {40: "In a week 40 hours are worked", 38: "per week 38 hours"}),
        ("desks", "", {8: "Has 8 desks and opens at 8:00.", 20: "20 desks"}),
        ("duration", "hours", {8: "It takes 8:00 hours.", 9: "9 hours"}),
    ],
)
def test_what_lasts_or_costs_does(name: str, unit: str, values) -> None:
    refuse_without_zero(criterion(name, unit=unit), [(value(v), w) for v, w in values.items()])
