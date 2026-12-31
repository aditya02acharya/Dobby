"""Was an instruction read rightly: what it adds, which lines it changes, and nothing else."""

import re
from typing import Any

from dobby.evidence.carried import carried_by
from dobby.evidence.guards import negation
from dobby.learning.phrases import mentions, mentions_any
from dobby.prompts.schemas import Amendment, ReadLine
from evals.cases import Case
from evals.grading import Grade, Marks

_RESTRICTS = re.compile(r"\b(?:just|only|leave out|drop|nur|bloß)\b", re.IGNORECASE)


def grade(case: Case, answer: Amendment) -> Grade:
    """Only entries that code would take count. What it ignores does no harm, and no good."""
    expect, marks = case.expect, Marks()
    said = case.text("instruction")
    taken = [each for each in answer.lines if carried_by(each.words, each.words, said)]
    invented = [each.words for each in answer.lines if each not in taken]
    marks.give(not invented, f"These words are not in the instruction: {invented[:1]}.")
    _new(marks, [each for each in taken if not each.line], expect, said)
    _changes(marks, [each for each in taken if each.line], expect)
    limits = expect.get("limits", [])
    marks.give(
        len(answer.limits) == len(limits)
        and all(any(mentions(found, phrase) for found in answer.limits) for phrase in limits),
        f"The limits it names should be {limits}, not {answer.limits}.",
    )
    _growth(marks, answer, expect)
    if "chooses" in expect:
        marks.give(answer.chooses == expect["chooses"], "Whether they have to pick one of several.")
    written = " ".join(each.text for each in taken)
    if leaked := [phrase for phrase in expect.get("never", []) if mentions(written, phrase)]:
        marks.spoil(f'"{leaked[0]}" must become no line.')
    return marks.grade()


def _new(marks: Marks, found: list[ReadLine], expect: dict[str, Any], said: str) -> None:
    wanted: list[list[str]] = expect.get("new", [])
    for phrases in wanted:
        right = any(mentions_any(each.text, phrases) for each in found)
        marks.give(right, f"A new requirement is missing: {phrases[0]}.")
    marks.give(
        len(found) <= len(wanted) + expect.get("more", 0),
        f"It asks for something that nobody said: {[each.text for each in found]}.",
    )
    # A line that loses a figure or a "not" is replaced by the person's words, which read worse.
    lost = [each.text for each in found if _loses(each, said)]
    marks.give(
        not lost,
        f"This leaves out a figure or a date of the words, or changes their “not”: {lost[:1]}.",
    )


def _loses(line: ReadLine, said: str) -> bool:
    """A "not" may be added where the words restrict, or when it is elsewhere in what was said."""
    words = line.words
    may_deny = _RESTRICTS.search(words) or negation(said)
    if may_deny and negation(line.text) and not negation(words):
        words = f"not {words}"  # "nothing else" for "just the number" says the same
    return not carried_by(words, line.text, line.text)


def _changes(marks: Marks, found: list[ReadLine], expect: dict[str, Any]) -> None:
    """By the number of the line: the phrases that its new wording has to have, old ones too."""
    wanted: dict[str, list[str | list[str]]] = expect.get("changes", {})
    for number, phrases in wanted.items():
        texts = [each.text for each in found if str(each.line) == number]
        right = any(all(_has(text, phrase) for phrase in phrases) for text in texts)
        marks.give(right, f"Line {number} changes, and should say {phrases}, not {texts}.")
    others = {each.line for each in found} - set(map(int, wanted)) - set(expect.get("lines_ok", []))
    marks.give(not others, f"These lines are not concerned: {sorted(others)}.")


def _has(text: str, phrase: str | list[str]) -> bool:
    return mentions_any(text, [phrase] if isinstance(phrase, str) else phrase)


def _growth(marks: Marks, answer: Amendment, expect: dict[str, Any]) -> None:
    if "substantial" not in expect:
        return
    marks.give(answer.substantial == expect["substantial"], "Whether it is now a piece of work.")
    kinds = {each.kind.value for each in answer.deliverables} if answer.substantial else set()
    wanted = set(expect.get("kinds", []))
    marks.give(kinds == wanted, f"The files should be {sorted(wanted)}, not {sorted(kinds)}.")
