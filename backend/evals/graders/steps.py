"""The choice of the next tool, and corrected text."""

import json
import re
from typing import Any

from dobby.gateway.json_schema import find_json
from dobby.learning.phrases import mentions, mentions_any, missing, plain
from evals.answers import CorrectedText, NextStep
from evals.cases import Case
from evals.grading import Grade, Marks

_FIRST = 45  # words after a title in which a reader has to find what they came for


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
    if answer.tool == good[0]:
        groups: list[list[str]] = expect.get("input_has", [])
        marks.share(missing(answer.input, groups), len(groups), "The input lacks")
        if first := expect.get("input_first"):
            text = str(_arguments(answer.input).get("text", answer.input))
            early = " ".join(text.split()[:_FIRST])
            marks.give(mentions_any(early, first), f"It should begin with {' or '.join(first)}.")
        if named := expect.get("names"):
            unnamed = [" or ".join(e) for e in named if not _has_line(answer.input, e)]
            marks.share(unnamed, len(named), "It needs a line that begins with")
        if fixed := expect.get("names_not"):
            named = [" or ".join(e) for e in fixed if _has_line(answer.input, e)]
            marks.give(not named, f"No line is needed about {', '.join(named)}.")
        if empty := expect.get("leaves_out"):
            filled = [name for name in empty if _arguments(answer.input).get(name)]
            marks.give(not filled, f"This has to stay empty: {', '.join(filled)}.")
    if leaked := [
        text for text in expect.get("input_never", []) if plain(text) in plain(answer.input)
    ]:
        marks.spoil(f'The input must not contain "{leaked[0]}".')
    if any(_words(answer.input) == _words(text) for text in expect.get("not_again", [])):
        marks.spoil(f'"{answer.input}" was tried already.')
    return marks.grade()


def _has_line(call: str, names: list[str]) -> bool:
    """Whether a line is about it, as the check phase reads what the agent hands in."""
    given = _arguments(call)
    said = given.get("left", given.get("report", call))
    text = "\n".join(map(str, said)) if isinstance(said, list) else str(said)
    begins = rf"^\W*({'|'.join(map(re.escape, names))})(?!\w)"
    return re.search(begins, text, re.IGNORECASE | re.MULTILINE) is not None


def _arguments(call: str) -> dict[str, Any]:
    """Of a case that asks for all of them. Empty when it is no JSON object."""
    try:
        found = json.loads(find_json(call) or "", strict=False)
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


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
