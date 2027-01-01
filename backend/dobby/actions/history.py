"""What the job's earlier actions say about a new proposal: is it a repeat, or a new version?"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Act, ActionStatus, Ask, CommandKind, Permission
from dobby.core.errors import Conflict, Invalid
from dobby.sources.said import in_force, is_put_together, standing
from dobby.store.tables import ActionRow, AskAnswerRow, CommandRow, QuestionRow

from .executors import Prepared
from .figures import OPENS_A_PAGE
from .proposal import has_same_effect, is_same_action
from .records import OPEN, is_by_limits

_ABANDONED = frozenset({ActionStatus.DENIED, ActionStatus.VOIDED, ActionStatus.EXPIRED})
_UNSETTLED = frozenset({ActionStatus.EXECUTING, ActionStatus.UNKNOWN})


async def last_instruction(session: AsyncSession, job_id: str) -> datetime | None:
    """When a person last told this job something. It can make a repeated request a new one. "Go on"
    says nothing new: Dobby writes that instruction. What they decided for it may."""
    instructions = select(CommandRow).where(
        CommandRow.job_id == job_id, CommandRow.kind.in_([CommandKind.STEER, CommandKind.REVISE])
    )
    commands = (await session.scalars(instructions)).all()
    decided = select(AskAnswerRow).where(AskAnswerRow.job_id == job_id)
    decisions = standing(commands, await session.scalars(decided))
    answers = select(func.max(QuestionRow.answered_at)).where(QuestionRow.job_id == job_id)
    moments = [
        *(each.at for each in in_force(commands) if not is_put_together(each)),
        *(each.at for each in decisions if each.words or _wants_an_action(each)),
        await session.scalar(answers),
    ]
    return max((moment for moment in moments if moment), default=None)


def _wants_an_action(decision: AskAnswerRow) -> bool:
    asked = Ask.model_validate(decision.asked)
    return decision.answer is not None and asked.answers[decision.answer].act == Act.PROPOSE


def already(
    earlier: Sequence[ActionRow],
    canonical: bytes,
    allowed: Permission,
    instructed_at: datetime | None,
    *,
    once_more: bool | None,
) -> ActionRow | None:
    """The record that answers this request already, so that nobody is asked and nothing is done
    twice.

    What was refused may be asked for again once a person has said something new. What was done
    only when the agent says that it is to happen `once_more`: a word about something else is no
    reason. None: its tool has no way to say so, and then a new word has to do.
    """

    def said_since(moment: datetime | None) -> bool:
        return moment is None or (instructed_at is not None and instructed_at > moment)

    for row in reversed(earlier):
        if row.status in _UNSETTLED and has_same_effect(row, canonical):
            return row
        if row.status == ActionStatus.CONFIRMED and has_same_effect(row, canonical):
            if not (said_since(row.finished_at) if once_more is None else once_more):
                return row
        elif row.status in OPEN and is_same_action(row, canonical):
            return row
        elif row.status == ActionStatus.DENIED and is_same_action(row, canonical):
            still_no = allowed == Permission.DENY
            if still_no if is_by_limits(row) else not said_since(row.decided_at):
                return row
    return None


def is_repeat(earlier: Sequence[ActionRow], tool: str, canonical: bytes) -> bool:
    """Whether the same has happened in this job. Reading a page twice harms nobody."""
    return tool != OPENS_A_PAGE and any(
        row.status == ActionStatus.CONFIRMED and has_same_effect(row, canonical) for row in earlier
    )


def replaced_by(
    earlier: Sequence[ActionRow],
    tool: str,
    prepared: Prepared,
    canonical: bytes,
    replaces_id: str | None,
) -> ActionRow | None:
    """The earlier action that this one is a new version of."""
    if replaces_id is not None:
        for row in earlier:
            if row.id == replaces_id:
                if row.status in OPEN | _ABANDONED | {ActionStatus.FAILED}:
                    return row
                raise Conflict(
                    f"{row.title} is {row.status}, so it cannot be replaced. Leave out "
                    "`replaces_id` to propose something new."
                )
        raise Invalid(f'This job has no action "{replaces_id}" to replace.')
    # Two open proposals of one effect, with other terms, would both be carried out.
    for row in reversed(earlier):
        if row.status in OPEN and has_same_effect(row, canonical):
            return row
    # The agent may not say that it is trying again after a refusal. The person should still see
    # what is different this time.
    continued = {row.replaces_id for row in earlier}
    for row in reversed(earlier):
        if row.tool == tool and row.destination == prepared.destination:
            is_retry = row.status in _ABANDONED and row.id not in continued
            return row if is_retry else None
    return None
