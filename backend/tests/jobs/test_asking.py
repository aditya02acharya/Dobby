import pytest
from pydantic import ValidationError

from dobby.contract import AskAnswer, Effect, MaterialIn
from dobby.jobs.asking import AT_START, LATER, Point, asked, guess_in

RECIPIENT, COST, RESULT, LITTLE = Effect


def at_start(*points: Point, short_answer: bool = False) -> list[bool]:
    return asked(points, already=0, most=AT_START, short_answer=short_answer)


def test_what_cannot_be_guessed_is_asked_whatever_else_is_open():
    outline = Point("", RESULT)
    guesses = [Point("x", RECIPIENT)] * 3
    assert at_start(*guesses, outline) == [True, True, False, True]
    assert at_start(outline, outline, outline) == [True, True, True]
    assert asked([outline], already=3, most=LATER, short_answer=False) == [True]


def test_the_heaviest_guesses_are_asked():
    """ "Length?", "Year?", "Ann or the clerk?": a wrong recipient cannot be taken back."""
    points = [Point("Two pages", RESULT), Point("2026", RESULT), Point("The clerk", RECIPIENT)]
    assert at_start(*points) == [True, False, True]


def test_what_changes_little_is_only_noted():
    assert at_start(Point("A4", LITTLE)) == [False]


@pytest.mark.parametrize(("already", "expected"), [(0, True), (2, True), (3, False), (7, False)])
def test_later_three_are_open_at_once(already: int, expected: bool):
    point = Point("2026", COST)
    assert asked([point], already=already, most=LATER, short_answer=False) == [expected]


def test_a_short_answer_waits_only_for_what_it_cannot_guess():
    points = [Point("The clerk", RECIPIENT), Point("  ", LITTLE)]
    assert at_start(*points, short_answer=True) == [False, True]


@pytest.mark.parametrize("said", ["", "  ", "None", "none.", "N/A", "-", "No assumption."])
def test_a_word_for_no_guess_is_no_guess(said: str):
    assert guess_in(said) == ""


def test_a_guess_keeps_its_words():
    assert guess_in(" None of the old buses. ") == "None of the old buses."


def test_an_answer_says_something():
    assert AskAnswer(answer=0).words == ""
    assert AskAnswer(materials=[MaterialIn(file_id="fil_1")]).answer is None
    with pytest.raises(ValidationError, match="Choose an answer, write one, or hand over a file"):
        AskAnswer(words="  ")
