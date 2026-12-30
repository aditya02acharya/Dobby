"""What the job's earlier actions say about a new proposal: is it a repeat, or a new version?"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, CommandKind, Permission
from dobby.core.errors import Conflict, Invalid
from dobby.store.tables import ActionRow, CommandRow, QuestionRow

from .executors import Prepared
from .proposal import is_same_action
from .records import OPEN, is_by_limits

_ABANDONED = frozenset({ActionStatus.DENIED, ActionStatus.VOIDED, ActionStatus.EXPIRED})


async def last_instruction(session: AsyncSession, job_id: str) -> datetime | None:
    """When a person last told this job something. It can make a repeated request a new one."""
    commands = select(func.max(CommandRow.at)).where(
        CommandRow.job_id == job_id, CommandRow.kind.in_([CommandKind.STEER, CommandKind.REVISE])
    )
    answers = select(func.max(QuestionRow.answered_at)).where(QuestionRow.job_id == job_id)
    moments = [await session.scalar(commands), await session.scalar(answers)]
    return max((moment for moment in moments if moment), default=None)


def already(
    earlier: Sequence[ActionRow],
    canonical: bytes,
    allowed: Permission,
    instructed_at: datetime | None,
) -> ActionRow | None:
    """The record that answers this request already, so that nobody is asked and nothing is done
    twice. What was refused or done may be asked for again once a person has said something new."""
    for row in reversed(earlier):
        if not is_same_action(row, canonical):
            continue
        if row.status in OPEN or row.status in {ActionStatus.EXECUTING, ActionStatus.UNKNOWN}:
            return row
        if row.status == ActionStatus.DENIED and is_by_limits(row):
            return row if allowed == Permission.DENY else None
        settled_at = {
            ActionStatus.DENIED: row.decided_at,
            ActionStatus.CONFIRMED: row.finished_at,
        }.get(row.status)
        if settled_at and (instructed_at is None or instructed_at <= settled_at):
            return row
    return None


def replaced_by(
    earlier: Sequence[ActionRow], tool: str, prepared: Prepared, replaces_id: str | None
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
    # The agent may not say that it is trying again after a refusal. The person should still see
    # what is different this time.
    continued = {row.replaces_id for row in earlier}
    for row in reversed(earlier):
        if row.tool == tool and row.destination == prepared.destination:
            is_retry = row.status in _ABANDONED and row.id not in continued
            return row if is_retry else None
    return None
