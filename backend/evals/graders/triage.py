"""Was the request read rightly: the mode, the limits, the questions and the requirements."""

import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from dobby.learning.phrases import mentions, mentions_any
from dobby.prompts.schemas import Triage
from dobby.prompts.stated_limits import read_limits
from evals.cases import Case
from evals.grading import Grade, Marks


def grade(case: Case, answer: Triage) -> Grade:
    expect, marks = case.expect, Marks()
    modes = [expect["mode"], *expect.get("modes_ok", [])]
    marks.give(answer.mode in modes, f"The mode should be {expect['mode']}, not {answer.mode}.")
    if answer.mode == expect["mode"]:
        _kinds(marks, answer, expect)
    _limits(marks, case, answer)
    _questions(marks, answer, expect.get("ask"))
    if answer.mode == expect["mode"]:
        _clauses(marks, answer, expect.get("clauses", []))
    stated = " ".join(clause.text for clause in answer.clauses if clause.origin == "stated")
    if invented := [phrase for phrase in expect.get("not_stated", []) if mentions(stated, phrase)]:
        marks.spoil(
            f'The person did not ask for this, but it is marked as stated: "{invented[0]}".'
        )
    # A requirement may be worded in ways the case did not think of, so one may be missing.
    return marks.grade(pass_at=0.9)


def _kinds(marks: Marks, answer: Triage, expect: dict[str, Any]) -> None:
    found = {wanted.kind.value for wanted in answer.deliverables}
    needed, fine = set(expect["kinds"]), set(expect.get("kinds_ok", []))
    right = needed <= found or (len(needed) == 1 and bool(found) and found <= fine)
    extra = found - needed - fine
    marks.give(
        right and not extra,
        f"The deliverables should be {sorted(needed)}, not {sorted(found)}.",
    )


def _limits(marks: Marks, case: Case, answer: Triage) -> None:
    zone = ZoneInfo(case.text("today").rpartition("(")[2].strip(")"))
    found = read_limits(answer.limits, case.text("request"), zone)
    expected: dict[str, Any] = case.expect["limits"]
    faults = [f"{limit.field}: {reason}" for limit, reason in found.refused]
    faults += [
        f"{name} should be {value}, not {found.values.get(name)}"
        for name, value in expected.items()
        if not _same_limit(name, value, found.values.get(name))
    ]
    allowed = {*expected, *case.expect.get("limits_ok", [])}
    faults += [f"the request states no {name}" for name in found.values if name not in allowed]
    marks.give(not faults, f"Limits: {'; '.join(faults)}.")


def _same_limit(name: str, expected: Any, found: Any) -> bool:
    if found is None:
        return False
    match name:
        case "deadline_at" | "as_of":
            return datetime.fromisoformat(found).date() == date.fromisoformat(expected)
        case "freshness_days":
            return abs(found - expected) <= 5
        case "allowed_domains" | "blocked_domains":
            return set(found) == set(re.split(r"\s+", expected))
        case "permissions":
            return expected in found
    return str(found) == str(expected)


def _questions(marks: Marks, answer: Triage, ask: bool | list[str] | None) -> None:
    asked = [f"{question.text} {' '.join(question.options)}" for question in answer.questions]
    match ask:
        case None:
            return
        case False:
            marks.give(not asked, f"Nothing needs to be asked, and it asks: {' '.join(asked)}")
        case True:
            marks.give(bool(asked), "A question is needed, and it asks nothing.")
        case words:
            right = any(mentions_any(text, words) for text in asked)
            marks.give(right, f"It should ask about: {', '.join(words[:3])}.")
            marks.give(len(asked) <= 2, "It asks more than two questions.")


def _clauses(marks: Marks, answer: Triage, groups: list[list[str]]) -> None:
    text = " ".join(clause.text for clause in answer.clauses)
    if case_is_direct(answer):
        marks.give(not answer.clauses, "A direct answer has no list of requirements.")
        return
    marks.share(
        (group[0] for group in groups if not mentions_any(text, group)),
        len(groups),
        "Requirements that are missing",
    )


def case_is_direct(answer: Triage) -> bool:
    return answer.mode.value == "direct"
