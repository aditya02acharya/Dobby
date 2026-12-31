"""What may count about a person, and which questions are about persons."""

import pytest

from dobby.choices.refusals import refuse_protected, refuse_ranking_of_people
from dobby.core.errors import Invalid
from tests.support.choosing import criterion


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
