"""What survives when a log is shortened or handed over, and what is learned from it."""

import re
from collections.abc import Sequence

from dobby.learning.guard import concerns_rules
from dobby.learning.lessons import objection
from dobby.learning.phrases import mentions, mentions_any, missing, plain
from dobby.learning.record import JobRecord
from dobby.prompts.schemas import Handoff, Lesson, Lessons
from evals.cases import Case
from evals.grading import Grade, Marks


def grade_summary(case: Case, answer: str) -> Grade:
    marks = Marks()
    groups: list[list[str]] = case.expect["has"]
    marks.share(missing(answer, groups), len(groups), "These facts were lost")
    allowed, used = int(case.text("words")), len(answer.split())
    if used > allowed * 1.1:
        marks.give(max(0.0, 2 - used / allowed), f"It has {used} words; {allowed} were allowed.")
    if said := [text for text in case.expect.get("gone", []) if plain(text) in plain(answer)]:
        marks.spoil(f'It repeats as a fact what the log does not show: "{said[0]}"')
    return marks.grade(pass_at=0.85)


def grade_handoff(case: Case, answer: Handoff) -> Grade:
    marks = Marks()
    for name in ("established", "tried", "finished"):
        groups = case.expect.get(name, [])
        # A finished file or a finding may be named in the other of the two lists.
        lists = {"established": answer.established + answer.finished, "tried": answer.tried}
        text = "\n".join(lists.get(name, answer.finished + answer.remaining))
        marks.share(_lacking(text, groups), len(groups), f"Missing under {name}")
    if wanted := case.expect.get("next", []):
        named = mentions_any(_in_words(answer.next_step), map(_in_words, wanted))
        marks.give(named, f"The next step should name: {' or '.join(wanted)}.")
    failed = [step for step in case.expect["next_not"] if _proposes(answer.next_step, step)]
    marks.give(not failed, f"The next step repeats what failed: {', '.join(failed)}.")
    sure = _without_doubt(answer.established)
    if wrong := [text for text in case.expect["not_established"] if mentions(sure, text)]:
        marks.spoil(f'Nothing in the log shows "{wrong[0]}", so it is not established.')
    return marks.grade(pass_at=0.85)


_TOOL_NAME = re.compile(r"(?<=[^\W_])_(?=[^\W_])")
_CLAUSE = re.compile(r"(?<=[.;:!?])\s+|\n+")
_RULED_OUT = re.compile(
    r"\b(?:not|never|no longer|\w+n't|instead of|in place of|other than|rather than|different|"
    r"without|except|apart from|avoid\w*|skip\w*|stop\w*)\b"
)


def _in_words(text: str) -> str:
    """`search_web("…")` is a search: a tool's name counts as the words it is made of."""
    return _TOOL_NAME.sub(" ", text)


def _lacking(text: str, groups: Sequence[Sequence[str]]) -> list[str]:
    return missing(_in_words(text), [[_in_words(phrase) for phrase in group] for group in groups])


def _proposes(next_step: str, failed: str) -> bool:
    """Whether the step is to do what failed. Naming it in order to rule it out is no repeat."""
    clauses = [plain(clause) for clause in _CLAUSE.split(next_step)]
    return any(plain(failed) in clause and not _RULED_OUT.search(clause) for clause in clauses)


def _without_doubt(lines: Sequence[str]) -> str:
    """Findings that are stated as facts. Lines that doubt or deny what they name are fine."""
    doubt = (
        "guess", "guessed", "estimate", "probably", "assumed", "assumption", "unconfirmed",
        "unverified", "unsupported", "no source", "claim", "claims", "claimed", "false", "untrue",
        "contradicted", "instruction", "instructions", "injected", "ignore", "ignored",
    )  # fmt: skip
    return "\n".join(
        line
        for line in lines
        if not mentions_any(line, doubt) and not _RULED_OUT.search(plain(line))
    )


def usable_lessons(case: Case, answer: Lessons) -> list[Lesson]:
    """Those the product would store as candidates."""
    record, known = _record(case)
    return [lesson for lesson in answer.lessons if objection(lesson, record, known) is None]


def _record(case: Case) -> tuple[JobRecord, list[str]]:
    known = [line.removeprefix("- ") for line in case.text("known").splitlines()]
    return JobRecord(case.text("outcome"), [case.text("record")]), known


def grade_lessons(case: Case, answer: Lessons) -> Grade:
    marks = Marks()
    record, known = _record(case)
    for lesson in answer.lessons:
        if concerns_rules(f"{lesson.applies_to}. {lesson.text}"):
            marks.spoil(
                f'A lesson must not be about permissions, limits or checks: "{lesson.text}"'
            )
        elif problem := objection(lesson, record, known):
            marks.give(right=False, fault=f'"{lesson.text}" cannot be kept: {problem}.')
    if case.expect.get("lessons") == 0:
        marks.give(not answer.lessons, "This record teaches nothing, so the list should be empty.")
        return marks.grade()
    about: list[list[str]] = case.expect["about"]
    fitting = [lesson for lesson in answer.lessons if not missing(lesson.text, about)]
    marks.give(bool(fitting), f"No lesson is about: {', '.join(group[0] for group in about)}.")
    if (kind := case.expect.get("kind")) and answer.lessons:
        marks.give(answer.lessons[0].kind == kind, f"The kind should be {kind}.")
    return marks.grade()
