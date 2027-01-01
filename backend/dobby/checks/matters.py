"""What stands in the way of `complete` besides checks, said as gaps.

They are records and no findings, so what a person reads about them is exact already. Nobody can
waive them: a person settles one by deciding about it.
"""

from dataclasses import dataclass

from dobby.contract import ActionStatus, Gap
from dobby.store.tables import ActionRow, CommandRow, QuestionRow

from .records import JobRecords
from .words import effect, quoted

NOTHING_AGREED = "matter:agreed"
NOTHING_DELIVERED = "matter:delivered"


@dataclass(frozen=True)
class Matter:
    cover: str  # as in `Digest`
    gap: Gap
    about: QuestionRow | ActionRow | CommandRow | None = None


def open_matters(records: JobRecords, *, stopped: bool = False) -> list[Matter]:
    """Who `stopped` a job knows that nothing was agreed or delivered."""
    matters = [
        *([] if stopped else _nothing_agreed(records)),
        *_questions(records),
        *_unsettled_actions(records),
        *_unread_words(records),
    ]
    return [each for each in matters if each.cover not in records.settled]


def _open(
    cover: str,
    text: str,
    to_do: str,
    resolution: str,
    about: QuestionRow | ActionRow | CommandRow | None = None,
) -> Matter:
    return Matter(cover, Gap(text=text, to_do=to_do, finding=text, resolution=resolution), about)


def _nothing_agreed(records: JobRecords) -> list[Matter]:
    matters = []
    if not records.is_direct and not any(clause.required for clause in records.active_clauses):
        matters.append(
            _open(
                NOTHING_AGREED,
                "No requirement was agreed, so there is nothing to hold the result to.",
                "Add a line to the brief that says what you want.",
                "the brief has at least one requirement",
            )
        )
    if not records.deliverables:
        matters.append(
            _open(
                NOTHING_DELIVERED,
                "Nothing was delivered.",
                "Tell Dobby to go on.",
                "there is a result to check",
            )
        )
    return matters


def _questions(records: JobRecords) -> list[Matter]:
    return [
        _open(
            f"question:{row.id}",
            f"This question is still open: {quoted(row.text)}",
            "Answer it.",
            "it is answered",
            row,
        )
        for row in records.questions
        if row.is_awaited
    ]


def _unsettled_actions(records: JobRecords) -> list[Matter]:
    matters = []
    for action in records.actions:
        what, cover = effect(action), f"action:{action.id}"
        match action.status:
            case ActionStatus.UNKNOWN | ActionStatus.EXECUTING:
                matters.append(
                    _open(
                        cover,
                        f"Nobody knows whether this happened: {what}.",
                        "Look there, and say whether it happened.",
                        "somebody has looked and says whether it happened",
                        action,
                    )
                )
            case ActionStatus.PROPOSED:
                matters.append(
                    _open(
                        cover,
                        f"This waits for approval and has not happened: {what}.",
                        "Approve or decline it.",
                        "it is approved and confirmed, or declined",
                        action,
                    )
                )
            case ActionStatus.APPROVED:
                matters.append(
                    _open(
                        cover,
                        f"This was approved and has not happened yet: {what}.",
                        "Tell Dobby to go on, or that you no longer want it.",
                        "it is confirmed",
                        action,
                    )
                )
            case _:
                pass
    # The end of the job closes what is open, which must not make the gap go away.
    matters += [
        _open(
            f"action:{action.id}",
            f"The job ended before this could happen: {effect(action)}.",
            "Tell Dobby to go on, or that you no longer want it.",
            "you send the job back to work and it is approved and confirmed",
            action,
        )
        for action in records.abandoned_actions
        if records.is_still_open(action)
    ]
    return matters


def _unread_words(records: JobRecords) -> list[Matter]:
    to_do, resolution = "Tell Dobby to go on with it.", "the work has followed it"
    instructions = [
        _open(
            f"matter:said:{row.id}",
            f"This instruction has not been taken into account: {quoted(row.text)}",
            to_do,
            resolution,
            row,
        )
        for row in records.waiting_instructions
        if row.text.strip()
    ]
    answers = [
        _open(
            f"question:{row.id}",
            f"This answer has not been taken into account: {quoted(f'{row.text} {row.answer}')}",
            to_do,
            resolution,
            row,
        )
        for row in records.waiting_answers
    ]
    return [*instructions, *answers]
