"""What stands in the way of `complete` besides checks, said as gaps. Nobody can waive these.

They are records and no findings, so what a person reads about them is exact already.
"""

from dobby.contract import ActionStatus, Gap

from .records import JobRecords
from .words import effect, quoted


def open_matters(records: JobRecords, *, stopped: bool = False) -> list[Gap]:
    """What stands in the way of `complete` besides checks. Nobody can waive these. Who `stopped`
    a job knows that nothing was agreed or delivered."""
    return [
        *([] if stopped else _nothing_agreed(records)),
        *_questions(records),
        *_unsettled_actions(records),
        *_unread_words(records),
    ]


def _open(text: str, to_do: str, resolution: str) -> Gap:
    return Gap(text=text, to_do=to_do, finding=text, resolution=resolution)


def _nothing_agreed(records: JobRecords) -> list[Gap]:
    gaps = []
    if not records.is_direct and not any(clause.required for clause in records.active_clauses):
        gaps.append(
            _open(
                "No requirement was agreed, so there is nothing to hold the result to.",
                "Add a line to the brief that says what you want.",
                "the brief has at least one requirement",
            )
        )
    if not records.deliverables:
        gaps.append(
            _open("Nothing was delivered.", "Tell Dobby to go on.", "there is a result to check")
        )
    return gaps


def _questions(records: JobRecords) -> list[Gap]:
    return [
        _open(f"This question is still open: {quoted(row.text)}", "Answer it.", "it is answered")
        for row in records.questions
        if row.is_awaited
    ]


def _unsettled_actions(records: JobRecords) -> list[Gap]:
    gaps = []
    for action in records.actions:
        what = effect(action)
        match action.status:
            case ActionStatus.UNKNOWN | ActionStatus.EXECUTING:
                gaps.append(
                    _open(
                        f"Nobody knows whether this happened: {what}.",
                        "Look there, and say whether it happened.",
                        "somebody has looked and says whether it happened",
                    )
                )
            case ActionStatus.PROPOSED:
                gaps.append(
                    _open(
                        f"This waits for approval and has not happened: {what}.",
                        "Approve or decline it.",
                        "it is approved and confirmed, or declined",
                    )
                )
            case ActionStatus.APPROVED:
                gaps.append(
                    _open(
                        f"This was approved and has not happened yet: {what}.",
                        "Tell Dobby to go on, or that you no longer want it.",
                        "it is confirmed",
                    )
                )
            case _:
                pass
    # The end of the job closes what is open, which must not make the gap go away.
    gaps += [
        _open(
            f"The job ended before this could happen: {effect(action)}.",
            "Tell Dobby to go on, or that you no longer want it.",
            "you send the job back to work and it is approved and confirmed",
        )
        for action in records.abandoned_actions
        if records.cut_short(action)
    ]
    return gaps


def _unread_words(records: JobRecords) -> list[Gap]:
    said = [("instruction", row.text) for row in records.waiting_instructions if row.text.strip()]
    said += [("answer", f"{row.text} {row.answer}") for row in records.waiting_answers]
    return [
        _open(
            f"This {what} has not been taken into account: {quoted(words)}",
            "Tell Dobby to go on with it.",
            "the work has followed it",
        )
        for what, words in said
    ]
