"""The questions that code writes about an ended job, with their ready answers.

They are for what only a person can settle: a question of fact, which no model has a say in, and
everything else when no model has written a better one.
"""

from collections.abc import Sequence
from typing import Any

from dobby.contract import Act, ActionStatus, Ask, Passage, ReadyAnswer, Spot
from dobby.core.canonical import fingerprint
from dobby.store.tables import ActionRow, QuestionRow

from .causes import Cause, State, why_left
from .gaps import is_it_right, plain_finding
from .left_open import LIMIT, LeftOpen
from .matters import NOTHING_AGREED, Matter
from .plan import PlannedCheck
from .words import effect, ended, listed, readings_of

RUN_IT = "To run it yourself"  # the label of the proof that has the command
_LINE = 160  # characters of a line of the brief that a question can quote
_MOST_ANSWERS = 4
_UNCHANGED = "Nothing in the work changes."
_LEAVE_IT = ReadyAnswer(label="Leave it as it is", follows=_UNCHANGED, act=Act.SETTLE)


def ask(left: LeftOpen, covers: Sequence[str], text: str, **more: Any) -> Ask:
    """Known by what it covers, what was found and the answers: one to a page that shows others
    must not be taken for one of these."""
    made = Ask(id="", text=text, covers=list(covers), **more)
    return made.model_copy(update={"id": ask_id(made, left.findings)})


def ask_id(made: Ask, findings: dict[str, str]) -> str:
    found = {each: findings.get(each) for each in made.covers}
    return f"ask_{fingerprint([found, made.answers])[:20]}"


def result_name(check: PlannedCheck) -> str:
    """ "“The report”", or "the result" for what is about all of it."""
    deliverable = check.subject.deliverable
    return f"“{deliverable.title}”" if deliverable else "the result"


# --- About a check ------------------------------------------------------------------------------


def about_cause(left: LeftOpen, cause: Cause, covers: Sequence[str], does: str) -> Ask:
    """`does`: what the next round is told when they want it changed."""
    first = cause.checks[0]
    text, answers = _asked(cause, first, does)
    return ask(
        left,
        covers,
        text,
        look_for=_look_for(cause),
        run=_command(first),
        answers=answers,
        spots=spots_of(cause),
        passages=passages_of(left, cause),
        clause_ids=lines_of(cause),
    )


def spots_of(cause: Cause) -> list[Spot]:
    """In the present files: a finding about an earlier version would not count any more."""
    found = []
    for check in cause.checks:
        now = {each.id: each.current_version for each in check.subject.records.deliverables}
        for each in map(Spot.model_validate, check.row.spots if check.row else []):
            version = now.get(each.deliverable_id, each.version)
            found.append(each.model_copy(update={"version": version}))
    return list({each.model_dump_json(): each for each in found}.values())


def lines_of(cause: Cause) -> list[str]:
    return [each.subject.clause.id for each in cause.checks if each.subject.clause]


def _asked(cause: Cause, check: PlannedCheck, does: str) -> tuple[str, list[ReadyAnswer]]:
    follows = "Dobby changes it in the next round."
    change = ReadyAnswer(label="Have it changed", follows=follows, act=Act.CHANGE, does=does)
    line = _line(check)
    match cause.state:
        case State.MISSING if check.row and check.row.lacks:
            return _does_it_work(cause)
        case State.MISSING | State.UNJUDGED:
            return _can_it_stand(check, line)
        case State.TWO_READINGS:
            text = (
                f"Is this met: {line}?" if line else f"Which is right about {result_name(check)}?"
            )
            return text, [_LEAVE_IT, change]
        case State.THEIRS:
            accept = ReadyAnswer(label="Yes, I accept it", follows=_UNCHANGED, act=Act.SETTLE)
            refuse = change.model_copy(update={"label": "No, have it changed"})
            return "Do you accept this?", [accept, refuse]
    text = f"Is this good enough: {line}?" if line else f"Can {result_name(check)} stay like this?"
    return text, [_LEAVE_IT, change]


def _line(check: PlannedCheck) -> str:
    """A long one stands in the brief, and the question names its number."""
    clause = check.subject.clause
    if clause is None:
        return ""
    words = " ".join(clause.text.split()).removesuffix(".")
    return f"“{words}”" if len(words) <= _LINE else f"line {clause.number} of the brief"


def _does_it_work(cause: Cause) -> tuple[str, list[ReadyAnswer]]:
    lacks = {name.casefold(): name for c in cause.checks if c.row for name in c.row.lacks}
    where = f"where {listed(lacks.values(), most=len(lacks))} can be used"
    return f"Does it work {where}?", [
        ReadyAnswer(label="It works", follows=_UNCHANGED, act=Act.SETTLE),
        ReadyAnswer(
            label="It still fails",
            follows="Say what you saw, and Dobby repairs it.",
            act=Act.HAND_OVER,
            does=f"Repair it. It still fails {where}.",
        ),
        ReadyAnswer(label="Leave it untried", follows=_UNCHANGED, act=Act.SETTLE),
    ]


def _can_it_stand(check: PlannedCheck, line: str) -> tuple[str, list[ReadyAnswer]]:
    wrong = ReadyAnswer(
        label="No",
        follows="Say what is wrong, and Dobby changes it.",
        act=Act.HAND_OVER,
        does=f"Put right what they found about {line or result_name(check)}.",
    )
    if line:
        yes = ReadyAnswer(label="Yes", follows=_UNCHANGED, act=Act.SETTLE)
        return f"Is this met: {line}?", [yes, wrong]
    leave = ReadyAnswer(label="Yes, leave it unchecked", follows=_UNCHANGED, act=Act.SETTLE)
    looked = wrong.model_copy(update={"label": "I looked, and it is wrong"})
    return f"Can {result_name(check)} do without this check?", [leave, looked]


def passages_of(left: LeftOpen, cause: Cause) -> list[Passage]:
    """What to compare before answering."""
    return [*_to_compare(cause), *_positions(left, cause)]


def _positions(left: LeftOpen, cause: Cause) -> list[Passage]:
    """What each source says, where they differ about it."""
    titles = {each.id: each.title for each in left.records.sources}
    return [
        Passage(
            title=titles.get(each.get("source_id") or "", "") or conflict.summary,
            about=each.get("note") or "",
            text=str(each["value"]),
            source_id=each.get("source_id"),
        )
        for conflict in left.conflicts
        if conflict.id in cause.conflict_ids
        for each in conflict.positions
    ]


def _look_for(cause: Cause) -> str:
    check = cause.checks[0]
    row, said = check.row, [plain_finding(check)]
    if row is None:
        return said[0]
    match cause.state:
        case State.TWO_READINGS:
            return "Dobby had it judged twice, and the answers differ."
        case State.MISSING if row.lacks:
            return said[0]
        case State.MISSING | State.UNJUDGED:
            unknown = f"Nobody could check whether {is_it_right(check)}."
            said = [*([] if check.subject.clause else [unknown]), *said]
        case State.LEFT if row.accepted_in:
            said.append(f"You accepted it in round {row.accepted_in}, as it was then.")
        case State.LEFT if not why_left(check):
            said.append("It was so at the end of the round before, too.")
        case _:
            pass
    return " ".join(dict.fromkeys(filter(None, said)))


def _command(check: PlannedCheck) -> str:
    proofs = check.row.proofs if check.row else []
    return next((each["content"] for each in proofs if each["label"] == RUN_IT), "")


def _to_compare(cause: Cause) -> list[Passage]:
    passages = []
    for check in cause.checks:
        if check.row and cause.state == State.TWO_READINGS and check.row.judged_again:
            fault, none = readings_of(check.row.summary)
            passages += [
                Passage(title="One found a fault", text=fault),
                Passage(title="The other found none", text=none),
            ]
        if check.row and cause.state == State.LEFT and (reason := why_left(check)):
            passages.append(Passage(title="Why Dobby left it", text=reason))
        if check.row and check.row.accepted_finding:
            passages.append(Passage(title="What you accepted", text=check.row.accepted_finding))
    return passages


# --- About a matter -----------------------------------------------------------------------------


def about_matter(left: LeftOpen, matter: Matter, covers: Sequence[str]) -> Ask | None:
    """None when it is Dobby's to do."""
    match matter.about:
        case QuestionRow() as question if question.answer is None:
            return _question(left, question, covers)
        case ActionRow() as action if action.status in {
            ActionStatus.UNKNOWN,
            ActionStatus.EXECUTING,
        }:
            return _did_it_happen(left, action, covers)
        case ActionRow() as action if not was_approved(action):
            return _shall_it_go(left, action, covers)
    if matter.cover != NOTHING_AGREED:
        return None
    return ask(
        left,
        covers,
        "What does the result have to be or have?",
        look_for="No line of the brief says it yet, so nothing could be held against it.",
        only_they_have_it=True,
    )


def was_approved(action: ActionRow) -> bool:
    """Also when the end of the job came first."""
    return action.status == ActionStatus.APPROVED or action.decided_by is not None


def _question(left: LeftOpen, row: QuestionRow, covers: Sequence[str]) -> Ask:
    few = len(row.options) <= _MOST_ANSWERS
    answers = [
        ReadyAnswer(
            label=option,
            follows="Dobby goes on with it.",
            act=Act.CHANGE,
            does=f"Go on with this: {ended(option)}",
        )
        for option in (row.options if few else [])
    ]
    look_for = row.why if few else f"{row.why} {ended('; '.join(row.options))}".strip()
    return ask(
        left,
        covers,
        row.text,
        look_for=look_for,
        answers=answers,
        only_they_have_it=not answers,
        clause_ids=[row.clause_id] if row.clause_id else [],
    )


def _did_it_happen(left: LeftOpen, row: ActionRow, covers: Sequence[str]) -> Ask:
    return ask(
        left,
        covers,
        f"Did this happen: {effect(row)}?",
        look_for=f"{row.receipt} Look there before you answer.".strip(),
        answers=[
            ReadyAnswer(label="It did", follows="Dobby will not do it again.", act=Act.HAPPENED),
            ReadyAnswer(
                label="It did not",
                follows="Dobby asks you before it tries again.",
                act=Act.DID_NOT_HAPPEN,
            ),
        ],
        passages=[_sent(row)],
    )


def _shall_it_go(left: LeftOpen, row: ActionRow, covers: Sequence[str]) -> Ask:
    return ask(
        left,
        covers,
        f"Is this still to be done: {effect(row)}?",
        look_for=f"{_why_not(left, row)} It has not happened.",
        answers=[
            ReadyAnswer(
                label="Yes, put it before me",
                follows="You see it once more, and it happens only when you approve.",
                act=Act.PROPOSE,
                does=f"Propose this again, for approval: {ended(effect(row))}",
            ),
            ReadyAnswer(label="No, leave it out", follows="It does not happen.", act=Act.SETTLE),
        ],
        passages=[_sent(row)],
    )


def _why_not(left: LeftOpen, row: ActionRow) -> str:
    if row.status == ActionStatus.PROPOSED or left.records.cut_short(row):
        return "The job ended before anybody decided about it."
    return "The job went on, and this was not put before you again."


def _sent(row: ActionRow) -> Passage:
    return Passage(
        title=row.title, about=row.destination, text=row.preview or row.reason, action_id=row.id
    )


def about_limit(left: LeftOpen) -> Ask:
    return ask(
        left,
        [LIMIT],
        "The time for this is used up. Go on?",
        look_for="What is there was checked. What is missing is listed below.",
        answers=[
            ReadyAnswer(
                label="Go on", follows="Dobby works on from where it stands.", act=Act.GO_ON
            ),
            ReadyAnswer(
                label="Take what is there", follows="What is missing stays open.", act=Act.SETTLE
            ),
        ],
    )
