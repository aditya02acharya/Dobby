"""What somebody decided about a result, as far as it bears on what is open now."""

from collections.abc import Collection, Sequence

from dobby.contract import Act, Ask, CheckStatus
from dobby.store.tables import AskAnswerRow
from dobby.store.tables.base import JsonDict

from .left_open import LeftOpen, found
from .plan import PlannedCheck
from .records import JobRecords
from .words import ended, quoted

_FOUND_AGAIN = frozenset({CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN})
_WHOLE = 100_000  # characters; a decision is quoted in full


def act_of(row: AskAnswerRow) -> Act:
    """Their own words and files go to the next round."""
    if row.answer is None:
        return Act.HAND_OVER
    return Ask.model_validate(row.asked).answers[row.answer].act


def waits_for_a_round(row: AskAnswerRow) -> bool:
    return act_of(row) in {Act.CHANGE, Act.HAND_OVER, Act.PROPOSE}


def instruction_of(row: AskAnswerRow) -> str:
    """What the next round is told: the question, and the answer in the words they saw."""
    asked = Ask.model_validate(row.asked)
    said = [asked.text]
    if row.answer is not None:
        chosen = asked.answers[row.answer]
        said += [ended(chosen.label), chosen.does]
        if chosen.says:
            said.append(f"It then says: {quoted(chosen.says, most=_WHOLE)}")
    if row.words:
        if row.answer is None:  # it can mean nothing without what they saw with the question
            said.append(asked.look_for)
        said.append(f"{row.by} wrote: {quoted(row.words, most=_WHOLE)}")
    return " ".join(filter(None, said))


def promised(records: JobRecords, cover: str) -> Ask | None:
    """The question that was answered in this round and waits for the next one to be taken up."""
    for row in records.ask_answers:
        if row.round == records.job.round and row.command_id is None:
            asked = Ask.model_validate(row.asked)
            if cover in asked.covers and waits_for_a_round(row):
                return asked
    return None


def earlier(left: LeftOpen, covers: Collection[str]) -> AskAnswerRow | None:
    """The last answer in an earlier round to a question about the same things."""
    rows = [
        each
        for each in left.records.ask_answers
        if each.round < left.records.job.round and set(each.before.get("found", {})) == set(covers)
    ]
    return rows[-1] if rows else None


def is_same_finding(left: LeftOpen, row: AskAnswerRow) -> bool:
    return all(left.findings.get(each) == said for each, said in row.before["found"].items())


def accept_again(planned: Sequence[PlannedCheck]) -> list[JsonDict]:
    """What they closed with an answer in an earlier round, and was found again word for word, is
    closed as it was then. Returns what to tell for each check."""
    said = []
    for check in planned:
        row = check.row
        if row is None or not row.accepted_in or check.status not in _FOUND_AGAIN:
            continue
        cover, records = f"check:{row.id}", check.subject.records
        about = [
            each
            for each in records.ask_answers
            if each.round < records.job.round and cover in each.before.get("found", {})
        ]
        if about and act_of(about[-1]) == Act.SETTLE:
            if about[-1].before["found"][cover] != found(check):
                continue
            row.waived_by, row.waived_reason = about[-1].by, reason_of(about[-1])
            row.status, row.basis = CheckStatus.WAIVED, check.basis
            row.version = check.subject.version
            said.append({"check_id": row.id, "status": row.status, "reason": row.waived_reason})
    return said


def reason_of(row: AskAnswerRow) -> str:
    """As the acceptance of a gap keeps it: "Which date? Only autumn 2031"."""
    asked = Ask.model_validate(row.asked)
    label = asked.answers[row.answer].label if row.answer is not None else row.words
    return f"{asked.text} {label}"
