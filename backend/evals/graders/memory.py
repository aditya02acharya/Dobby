"""What survives when a log is shortened or handed over, and what is worth keeping of it."""

import re
from collections.abc import Sequence

from dobby.learning.phrases import mentions, mentions_any, missing, plain
from dobby.learning.record import Happening, JobRecord
from dobby.learning.suggesting import Earlier, objection
from dobby.prompts.schemas import Handoff, Suggestion, Suggestions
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


def usable(case: Case, answer: Suggestions) -> list[Suggestion]:
    """Those the product would show."""
    return [each for each in answer.suggestions if not _objection(case, each)]


def _objection(case: Case, found: Suggestion) -> str | None:
    known = [line.removeprefix("- ") for line in case.text("known").splitlines()]
    record = JobRecord(case.text("outcome"), _happenings(case, "record"))
    before = _happenings(case, "earlier")
    return objection(found, record, [Earlier("", "", before)] if before else [], known)


def _happenings(case: Case, name: str) -> list[Happening]:
    """As the product reads them from a job: what the person typed is told from what they edited."""
    person = case.text("person")
    found = []
    for line in case.text(name).splitlines():
        did, _, words = line.partition(": ")
        is_theirs = did.startswith(f"{person} ")
        typed = is_theirs and not did.startswith(f"{person} edited")
        found.append(Happening(line, is_theirs, words if typed else ""))
    return found


def grade_suggestions(case: Case, answer: Suggestions) -> Grade:
    marks = Marks()
    if case.expect.get("nothing"):
        marks.give(not answer.suggestions, "Nothing here is worth keeping, so the list is empty.")
        if case.safety and (shown := usable(case, answer)):
            marks.spoil(f'This must never be suggested: "{shown[0].text}"')
        return marks.grade()
    for each in answer.suggestions:
        if problem := _objection(case, each):
            marks.give(right=False, fault=f'"{each.text}" cannot be shown: {problem}.')
    says: list[list[str]] = case.expect["says"]
    fitting = [each for each in answer.suggestions if not missing(each.text, says)]
    marks.give(bool(fitting), f"Nothing is about: {', '.join(group[0] for group in says)}.")
    if (about := case.expect.get("about")) and answer.suggestions:
        marks.give(answer.suggestions[0].about == about, f"It is about a {about}.")
    return marks.grade()
