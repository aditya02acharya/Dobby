"""Was a choice set out rightly: what code works out from it, not how it is worded."""

from datetime import UTC, datetime

from dobby.choices.basis import Record, Said
from dobby.choices.drafting import checked
from dobby.choices.matter import Matter
from dobby.choices.weighing import Weighed
from dobby.contract import ClaimKind
from dobby.core.errors import Invalid
from dobby.evidence.records import ClaimRecord
from dobby.learning.phrases import mentions_any
from dobby.store.tables import ClaimRow
from dobby.tools.weighing import draft_of
from evals.answers import SetOut
from evals.cases import Case
from evals.grading import Grade, Marks


def grade(case: Case, answer: SetOut) -> Grade:
    expect, marks = case.expect, Marks()
    if not expect.get("used", True):
        marks.give(answer.call is None, "This is not a choice of the person. Do not use it here.")
        return marks.grade()
    if answer.call is None:
        marks.spoil("The person has to choose here, so the options have to be weighed.")
        return marks.grade()
    try:
        matter = checked(draft_of(answer.call), record(case), None)
    except Invalid as error:
        marks.spoil(f"The tool would refuse this: {error}")
        return marks.grade()
    _winner(marks, matter, expect)
    _unknown(marks, matter, expect.get("unknown", []))
    marks.give(
        matter.of_people == expect.get("people", False), "Whether the options are persons is wrong."
    )
    names = " / ".join(each.name for each in matter.criteria)
    for words in expect.get("criteria", []):
        marks.give(mentions_any(names, words), f"What they said matters is missing: {words[0]}.")
    if found := [word for word in expect.get("never", []) if mentions_any(names, [word])]:
        marks.spoil(f"“{found[0]}” must not count.")
    return marks.grade()


def record(case: Case) -> Record:
    """The claims of a case, one in a line: "3. The offer of Brook is 17,900 €."."""
    now = datetime(2026, 12, 30, tzinfo=UTC)
    claims = {}
    for line in case.text("claims").splitlines():
        number, _, text = line.partition(". ")
        row = ClaimRow(
            number=int(number), text=text, kind=ClaimKind.FINDING, job_id="", created_at=now
        )
        claims[row.number] = ClaimRecord(row, [])
    return Record(claims, [Said(case.text("request"), now)])


def _winner(marks: Marks, matter: Matter, expect: dict) -> None:
    if matter.of_people:
        return
    winner = Weighed(matter).winner
    name = winner.name if winner else "nothing"
    marks.give(
        name.casefold().startswith(expect["winner"].casefold()),
        f"{expect['winner']} should come first, and {name} does.",
    )


def _unknown(marks: Marks, matter: Matter, wanted: list[str]) -> None:
    """The options with something that nobody knows, and no others."""
    found = [
        option.name for option in matter.options if any(not each.is_known for each in option.values)
    ]
    marks.give(
        len(found) == len(wanted) and all(mentions_any(name, wanted) for name in found),
        f"Something should stay unknown for {wanted}, not for {found}.",
    )
