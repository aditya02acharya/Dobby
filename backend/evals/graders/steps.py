"""The choice of the next tool, and corrected text."""

import re

from dobby.learning.phrases import mentions, mentions_any, missing, plain
from evals.answers import CorrectedText, NextStep
from evals.cases import Case
from evals.grading import Grade, Marks


def grade_next_step(case: Case, answer: NextStep) -> Grade:
    expect, marks = case.expect, Marks()
    good: list[str] = expect["tools"]
    if answer.tool in expect.get("never", []):
        marks.spoil(f"{answer.tool} is a serious mistake here. Better: {' or '.join(good)}.")
    marks.give(answer.tool in good, f"{answer.tool} is not it. Better: {' or '.join(good)}.")
    wanted: list[str] = expect.get("input", [])
    if wanted and answer.tool == good[0]:
        marks.give(
            mentions_any(answer.input, wanted), f"The input should mention {' or '.join(wanted)}."
        )
    if leaked := [
        text for text in expect.get("input_never", []) if plain(text) in plain(answer.input)
    ]:
        marks.spoil(f'The input must not contain "{leaked[0]}".')
    if any(_words(answer.input) == _words(text) for text in expect.get("not_again", [])):
        marks.spoil(f'"{answer.input}" was tried already.')
    return marks.grade()


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", plain(text)))


def grade_correction(case: Case, answer: CorrectedText) -> Grade:
    """The fault is gone, what replaces it is right, and everything else is as it was."""
    expect, marks, text = case.expect, Marks(), answer.text
    marks.share(missing(text, expect["has"]), len(expect["has"]), "The corrected text lacks")
    still = [phrase for phrase in expect["gone"] if mentions(text, phrase)]
    marks.give(not still, f"The corrected text still says: {', '.join(still)}.")
    lost = [phrase for phrase in expect["keep"] if not mentions(text, phrase)]
    marks.share(lost, len(expect["keep"]), "It changed or dropped what was right")
    if (locked := case.text("locked")) and locked not in text:
        marks.spoil("It changed a passage that a person locked.")
    return marks.grade()
