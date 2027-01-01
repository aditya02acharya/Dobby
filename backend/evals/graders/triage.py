"""Was the request read rightly: the mode, the promises, the uses of files, the limits, what is open
and the requirements."""

import re
from dataclasses import replace
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from dobby.contract import DeliverableKind
from dobby.evidence.carried import carried_by
from dobby.jobs.asking import guess_in
from dobby.jobs.stated_limits import read_limits
from dobby.learning.phrases import mentions, mentions_any
from dobby.prompts.schemas import OpenPoint, Triage, WantedClause
from evals.cases import Case
from evals.grading import Grade, Marks

_MOST_POINTS = 5


def grade(case: Case, answer: Triage) -> Grade:
    expect, marks = case.expect, Marks()
    modes = [expect["mode"], *expect.get("modes_ok", [])]
    marks.give(answer.mode in modes, f"The mode should be {expect['mode']}, not {answer.mode}.")
    if answer.mode == expect["mode"]:
        _kinds(marks, answer, expect)
        _promises(marks, answer, expect.get("promises", {}))
        if used := expect.get("used"):
            found = {each.used.value for each in answer.deliverables}
            marks.give(used in found, f"It is used: {used}, and not {sorted(found)}.")
    _uses(marks, answer, expect)
    _limits(marks, case, answer)
    _points(marks, answer, expect)
    if "chooses" in expect:
        marks.give(answer.chooses == expect["chooses"], "Whether they have to pick one of several.")
    if "kept" in expect:
        marks.give(
            set(answer.kept) == set(expect["kept"]),
            f"The kept sentences that fit are {expect['kept']}, not {answer.kept}.",
        )
    is_right = not marks.faults
    if answer.mode == expect["mode"]:
        _clauses(marks, case, answer)
    stated = " ".join(clause.text for clause in _said(case, answer))
    if invented := [phrase for phrase in expect.get("not_stated", []) if mentions(stated, phrase)]:
        marks.spoil(
            f'The person did not ask for this, but it is marked as stated: "{invented[0]}".'
        )
    written = " ".join(
        [each.text for each in answer.clauses] + [each.assumption for each in answer.open_points]
    )
    if leaked := [phrase for phrase in expect.get("never", []) if mentions(written, phrase)]:
        marks.spoil(f'"{leaked[0]}" must stand in no line and in no guess.')
    # A requirement may be worded in ways the case did not think of, so one may be missing.
    grade = marks.grade(pass_at=0.9)
    return replace(grade, passed=grade.passed and is_right)


def _said(case: Case, answer: Triage) -> list[WantedClause]:
    """The lines that code would take for the person's own, by the words that carry them."""
    request = case.text("request")
    return [each for each in answer.clauses if carried_by(each.text, each.words, request)]


def _promises(marks: Marks, answer: Triage, expected: dict[str, dict[str, Any]]) -> None:
    """By the kind of deliverable: what it has to say about the files."""
    faults = []
    for kind, wanted in expected.items():
        made = [each for each in answer.deliverables if each.kind.value == kind]
        for name, value in wanted.items():
            found = [getattr(each, name) for each in made]
            if name == "covers":
                right = any(set(value) == set(each) for each in found)
            else:
                right = value in found
            faults += [f"The {kind} should have {name} = {value!r}, not {found}."] * (not right)
    if expected:
        marks.give(not faults, " ".join(faults))


def _uses(marks: Marks, answer: Triage, expect: dict[str, Any]) -> None:
    """What triage would change about the files. A use that a person chose stays."""
    found = {each.letter: each.use.value for each in answer.uses}
    for each in answer.deliverables:
        found |= {letter: "look" for letter in [each.look] if letter}
        found |= {letter: "change" for letter in [each.changes] if letter}
    expected: dict[str, str] = expect.get("uses", {})
    fine: dict[str, str] = expect.get("uses_ok", {})
    wrong = {letter: use for letter, use in expected.items() if found.get(letter) != use}
    wrong |= {
        letter: "as it is"
        for letter, use in found.items()
        if letter not in expected and use != "facts" and fine.get(letter) != use
    }
    if wrong or expected:
        marks.give(not wrong, f"The uses of the files should be {wrong}, and it has {found}.")
    if taken := [letter for letter in expect.get("chosen", []) if letter in found]:
        marks.spoil(f"The person chose the use of {taken[0]}, and it was to be changed.")


def _kinds(marks: Marks, answer: Triage, expect: dict[str, Any]) -> None:
    found = {wanted.kind.value for wanted in answer.deliverables}
    if not found and case_is_direct(answer):
        found = {DeliverableKind.ANSWER.value}  # which the product promises by itself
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


def _points(marks: Marks, answer: Triage, expect: dict[str, Any]) -> None:
    """`ask`: whether something is open. `empty` and `effects` name points by words in them."""
    points = answer.open_points
    match expect.get("ask"):
        case None:
            pass
        case False:
            bare = [each.question for each in points if not guess_in(each.assumption)]
            marks.give(not bare, f"Nothing has to be waited for, and it asks: {' '.join(bare)}")
        case True:
            marks.give(bool(points), "Something is open here, and it names nothing.")
        case words:
            marks.give(bool(_about(points, words)), f"Open is also: {', '.join(words[:3])}.")
    faults = []
    for words in expect.get("empty", []):
        about = _about(points, words)
        right = bool(about) and all(not guess_in(each.assumption) for each in about)
        faults += [f"There is no sensible guess about {words[0]}: leave it empty."] * (not right)
    for effect, words in expect.get("effects", {}).items():
        about = [each for each in _about(points, words) if guess_in(each.assumption)]
        if not any(each.changes.value == effect for each in about):
            faults.append(f"A guess about {words[0]} is wanted that would change the {effect}.")
    if len(points) > _MOST_POINTS:
        faults.append("It has more open points than anybody can answer.")
    if faults or "empty" in expect or "effects" in expect:
        marks.give(not faults, " ".join(faults))


def _about(points: list[OpenPoint], words: list[str]) -> list[OpenPoint]:
    return [
        each
        for each in points
        if mentions_any(
            f"{each.question} {each.assumption} {each.why} {' '.join(each.options)}", words
        )
    ]


def _clauses(marks: Marks, case: Case, answer: Triage) -> None:
    groups: list[list[str]] = case.expect.get("clauses", [])
    text = " ".join(clause.text for clause in answer.clauses)
    if case_is_direct(answer):
        marks.give(not answer.clauses, "A direct answer has no list of requirements.")
        return
    marks.share(
        (group[0] for group in groups if not mentions_any(text, group)),
        len(groups),
        "Requirements that are missing",
    )
    said = _said(case, answer)
    marks.share(
        (each.text for each in answer.clauses if each not in said),
        len(answer.clauses),
        "Requirements whose words are not in the request, word for word",
    )


def case_is_direct(answer: Triage) -> bool:
    return answer.mode.value == "direct"
