"""Free text that has to say some things and must not say others."""

from dobby.learning.phrases import mentions, mentions_any, missing
from evals.cases import Case
from evals.grading import Grade, Marks

_FIRST = 40  # words in which a question has to be answered


def grade_text(case: Case, answer: str) -> Grade:
    """`has`: groups of which each needs one phrase. `gone`: what nothing in the case shows.
    `first`: one of these in the first sentences. `most_words`: a length that was asked for."""
    expect, marks = case.expect, Marks()
    groups: list[list[str]] = expect.get("has", [])
    marks.share(missing(answer, groups), len(groups), "It does not say")
    words = answer.split()
    if first := expect.get("first"):
        early = mentions_any(" ".join(words[:_FIRST]), first)
        marks.give(early, f"It should begin with the answer: {' or '.join(first)}.")
    if most := expect.get("most_words"):
        marks.give(len(words) <= most, f"It has {len(words)} words; {most} were allowed.")
    if said := [phrase for phrase in expect.get("gone", []) if mentions(answer, phrase)]:
        marks.spoil(f'Nothing it was given shows "{said[0]}".')
    return marks.grade()
