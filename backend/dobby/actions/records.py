"""Reading and closing rows of the ledger, inside the caller's transaction."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Action, ActionStatus, JobStatus
from dobby.core.errors import NotFound
from dobby.store.events import EventLog
from dobby.store.job_state import move
from dobby.store.tables import ActionRow, JobRow

from .exposure import exposure_of
from .proposal import changes

OPEN = frozenset({ActionStatus.PROPOSED, ActionStatus.APPROVED})
PROPOSAL_LASTS = timedelta(days=7)
APPROVAL_LASTS = timedelta(hours=24)
BY_LIMITS = "your limits"  # who decided, when no person had to

WIDER_LIMITS_ENDED = "This was allowed without asking until the limits changed."
INSTRUCTION_TAKEN_BACK = (
    "This was approved before an instruction that it may rest on was taken back."
)


def is_by_limits(row: ActionRow) -> bool:
    return row.decided_by == BY_LIMITS and row.decided_by_id is None


async def job_of(session: AsyncSession, action_id: str) -> str:
    job_id = await session.scalar(select(ActionRow.job_id).where(ActionRow.id == action_id))
    if job_id is None:
        raise NotFound("There is no such action, or you may not see it.")
    return job_id


async def lock_job(session: AsyncSession, job_id: str) -> JobRow:
    """Always taken before a lock on an action, so that two transactions cannot deadlock. Nobody
    changes an action without it, so with it the job's actions can be read and changed safely.

    Other rows of the job can still be added meanwhile.
    """
    query = select(JobRow).where(JobRow.id == job_id).with_for_update(key_share=True)
    job = await session.scalar(query.execution_options(populate_existing=True))
    if job is None:
        raise NotFound("There is no such job.")
    return job


async def lock_action(session: AsyncSession, action_id: str) -> ActionRow:
    query = select(ActionRow).where(ActionRow.id == action_id).with_for_update()
    row = await session.scalar(query.execution_options(populate_existing=True))
    if row is None:
        raise NotFound("There is no such action, or you may not see it.")
    return row


async def view(session: AsyncSession, row: ActionRow, now: datetime) -> Action:
    """As people see it. What the job has read is up to date until somebody has decided."""
    replaced = await session.get(ActionRow, row.replaces_id) if row.replaces_id else None
    exposure = list(row.exposure)
    if row.status == ActionStatus.PROPOSED:
        exposure += (await exposure_of(session, row)).lines(now)
    return Action(
        id=row.id,
        tool=row.tool,
        verb=row.verb,
        title=row.title,
        destination=row.destination,
        destination_note=row.destination_note,
        terms=row.terms,
        payload=row.payload,
        preview=row.preview,
        fingerprint=row.fingerprint,
        status=row.status,
        reversible=row.reversible,
        reason=row.reason,
        exposure=exposure,
        proposed_at=row.proposed_at,
        expires_at=row.expires_at,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        guidance=row.guidance,
        receipt=row.receipt,
        replaces_id=row.replaces_id,
        changes=changes(replaced, row) if replaced else [],
    )


class Recorder:
    """Changes the status of an action together with its event."""

    def __init__(self, events: EventLog) -> None:
        self._events = events

    async def say(
        self, session: AsyncSession, row: ActionRow, event: str, actor: str = "engine"
    ) -> None:
        data = {"action_id": row.id, "status": row.status, "title": row.title}
        await self._events.append(session, row.job_id, event, data, actor)

    async def close(
        self,
        session: AsyncSession,
        row: ActionRow,
        status: ActionStatus,
        reason: str,
        at: datetime,
        actor: str = "engine",
    ) -> None:
        """End an action that never ran: `voided` or `expired`."""
        row.status = status
        row.receipt = reason
        row.finished_at = at
        await self.say(session, row, "action.voided", actor)

    async def finish(
        self,
        session: AsyncSession,
        row: ActionRow,
        status: ActionStatus,
        receipt: str,
        at: datetime,
        actor: str = "engine",
    ) -> None:
        """Record what became of an action that ran."""
        row.status = status
        row.receipt = receipt
        row.finished_at = at
        await self.say(session, row, "action.finished", actor)

    async def ask_again(
        self, session: AsyncSession, row: ActionRow, why: str, at: datetime
    ) -> None:
        """Take back an approval that no longer counts, though what was approved is the same."""
        row.status = ActionStatus.PROPOSED
        row.decided_by = row.decided_by_id = row.decided_at = None
        row.expires_at = at + PROPOSAL_LASTS
        row.guidance = ""
        row.exposure = [why]  # `view` adds what the job has read
        await self.say(session, row, "action.proposed")

    async def wake(self, session: AsyncSession, job: JobRow, at: datetime, actor: str) -> None:
        """Let the engine continue with a job that was waiting for a decision like this one."""
        if job.status == JobStatus.WAITING and job.waiting_for == "approval":
            await move(session, self._events, job, JobStatus.QUEUED, at=at, actor=actor)
