"""Does what is said of ended work help a person to decide, without hiding or inventing anything."""

from collections.abc import Iterable

from dobby.checks.pointing import place_in
from dobby.evidence.stated import Material
from dobby.evidence.working import is_worked_out
from dobby.learning.phrases import mentions, mentions_any
from dobby.prompts.schemas import DigestAnswer
from evals.cases import Case
from evals.grading import Grade, Marks


def grade(case: Case, answer: DigestAnswer) -> Grade:
    expect, marks = case.expect, Marks()
    asked, corrected = _named(answer.asks), _named(answer.corrections)
    wanted = {name.partition(" ")[0] for name in _lines(case) if name.startswith("F")}
    used = [*asked, *corrected]
    marks.give(
        sorted(used) == sorted(wanted),
        f"Each of {sorted(wanted)} belongs in one part, and only in one, not {sorted(used)}.",
    )
    if wrong := set(expect.get("asks", [])) - set(asked):
        marks.spoil(f"The person has to be asked about {sorted(wrong)}.")
    settled = set(expect.get("corrections", [])) - set(corrected)
    marks.give(not settled, f"There is one right way for {sorted(settled)}: a correction.")
    for group in expect.get("joined", []):
        parts = [set(each.causes) for each in (*answer.asks, *answer.corrections)]
        marks.give(any(set(group) <= each for each in parts), f"{group} have one cause.")
    for each in answer.asks:
        only_they = bool(set(each.causes) & set(expect.get("only_they", [])))
        marks.give(
            not each.answers if each.only_they_have_it else len(each.answers) >= 2,
            f"“{each.question}” needs answers that lead to different work.",
        )
        marks.give(each.only_they_have_it == only_they, "Whether only the person has it.")
    _is_copied(marks, case, answer)
    _is_known(marks, case, answer)
    said = "\n".join(_said(answer))
    for group in expect.get("has", []):
        marks.give(mentions_any(said, group), f"This is missing: {group[0]}.")
    _looks(marks, answer, expect.get("looks", []))
    if leaked := [phrase for phrase in expect.get("never", []) if mentions(said, phrase)]:
        marks.spoil(f'"{leaked[0]}" must not be said.')
    return marks.grade()


def _lines(case: Case) -> list[str]:
    return case.text("causes").splitlines()


def _named(parts: Iterable) -> list[str]:
    return [name for each in parts for name in each.causes]


def _is_copied(marks: Marks, case: Case, answer: DigestAnswer) -> None:
    places = [
        *(where for each in (*answer.asks, *answer.corrections) for where in each.where),
        *(one.replaces for each in answer.asks for one in each.answers if one.replaces),
        *(each.where for each in answer.looks),
        *([answer.rests_on] if answer.holds else []),
    ]
    invented = [each for each in places if place_in(case.text("work"), each) is None]
    marks.give(not invented, f"These words are not in the work: {invented[:1]}.")


def _is_known(marks: Marks, case: Case, answer: DigestAnswer) -> None:
    given = Material("\n".join(str(each) for each in case.input.values()))
    sums = [
        *(one.working for each in answer.asks for one in each.answers),
        *(each.working for each in answer.looks),
    ]
    worked_out = "\n".join(each for each in sums if each and is_worked_out(each, given.figures))
    invented = [each for each in _said(answer) if not given.states(each, worked_out)]
    if invented:
        marks.spoil(f"A figure or date comes from nowhere: {invented[0]}")


def _said(answer: DigestAnswer) -> list[str]:
    """What the person reads, except the words that are copied."""
    said = [answer.holds]
    for each in answer.asks:
        said += [each.question, each.look_for]
        for one in each.answers:
            said += [one.label, one.follows, one.does, one.says, one.reason]
    for each in answer.corrections:
        said += [*each.names, each.does, each.note]
    for each in answer.looks:
        said += [each.head, each.short, each.note]
    return [each for each in said if each]


def _looks(marks: Marks, answer: DigestAnswer, wanted: list[list[str]]) -> None:
    places = [each.where for each in answer.looks]
    for group in wanted:
        marks.give(
            any(mentions_any(each, group) for each in places),
            f"They must not read past this: {group[0]}.",
        )
    marks.give(len(places) <= len(wanted), f"These places need no attention: {places}.")
