"""The text recommends what was worked out, or says why not. Code reads that, not a model."""

import pytest

from dobby.choices.agreement import disagreement, marked
from dobby.choices.matter import Instead, Matter
from tests.support.choosing import PRICE, SUPPLIERS, matter

CLOSE = matter([PRICE], {"Plan A": (100,), "Plan A plus": (103,), "Plan B": (190,)})


AGAINST = "The sentence that recommends speaks against Brandt. Say which one to take."


def said(text: str, given: Matter = SUPPLIERS) -> str:
    return disagreement(given, marked(text, 7))


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Take Brandt.[^c7] Kranz is cheaper.", ""),
        ("Wir empfehlen Brandt.[^c7]", ""),
        ("Take Kranz.[^c7]", "The text recommends Kranz, and Brandt comes first here."),
        ("Take Brandt or Kranz.[^c7]", "The sentence that recommends names more than one option."),
        ("Brandt, at 48,000 €,[^c2] is what we recommend.[^c7]", ""),
        ("Take the first.[^c7]", "The sentence that recommends does not name Brandt."),
        ("Take Kranz.[^c8]", ""),
        ("Do not take Brandt.[^c7]", AGAINST),
        ("We advise against the offer of Brandt.[^c7]", AGAINST),
        ("Von Brandt raten wir ab, also nicht Brandt.[^c7]", AGAINST),
        ("It is not close: take Brandt.[^c7]", ""),
        ("Not only Brandt is quick, but take it.[^c7]", ""),
        ("", ""),
    ],
)
def test_the_marked_sentence_names_what_comes_first(text: str, problem: str) -> None:
    assert said(text) == problem


def test_another_recommendation_needs_a_reason_and_the_name_of_the_first() -> None:
    reasoned = SUPPLIERS.model_copy(
        update={"instead": Instead(option="Kranz", because="They know the building.")}
    )
    assert said("Take Kranz.[^c7] Brandt comes first by the figures, but …", reasoned) == ""
    assert "Brandt comes first" in said("Take Kranz.[^c7]", reasoned)


def test_a_close_result_names_what_comes_near() -> None:
    assert said("Take Plan A.[^c7] Plan A plus costs hardly more.", CLOSE) == ""
    assert said("Take Plan A.[^c7]\n\nPlan A plus exists.", CLOSE) == (
        "The text recommends Plan A without saying how near Plan A plus comes."
    )
    assert "recommends Plan A plus" in said("Take Plan A plus.[^c7]", CLOSE)


def test_nobody_is_recommended_when_the_options_are_people() -> None:
    of_people = SUPPLIERS.model_copy(update={"of_people": True})
    assert "A person decides that" in said("Take Brandt.[^c7]", of_people)
    assert said("Brandt and Kranz can both start in May.[^c7]", of_people) == ""


def test_without_a_winner_a_recommendation_needs_a_reason() -> None:
    level = matter([PRICE], {"Brandt": (100,), "Kranz": (100,)})
    assert "nothing comes first" in said("Take Brandt.[^c7]", level)
    assert said("Nothing comes first.[^c7]", level) == ""
