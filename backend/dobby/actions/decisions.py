"""What people say about an action: whether it may happen, and whether it did."""

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    Action,
    ActionDecision,
    ActionStatus,
    EffectiveLimits,
    Permission,
    Person,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Forbidden, Invalid
from dobby.organisation.access import Authority, require_job
from dobby.store.session import Database
from dobby.store.tables import ActionRow, JobRow

from .exposure import exposure_of
from .figures import too_old
from .policy import Policy, for_action
from .records import APPROVAL_LASTS, Recorder, job_of, lock_action, view

_LONGEST_NOTE = 4_000

_RAN = frozenset(
    {
        ActionStatus.EXECUTING,
        ActionStatus.CONFIRMED,
        ActionStatus.FAILED,
        ActionStatus.UNKNOWN,
    }
)


class Decisions:
    def __init__(self, database: Database, clock: Clock, policy: Policy, record: Recorder) -> None:
        self._database = database
        self._clock = clock
        self._policy = policy
        self._record = record

    async def decide(self, action_id: str, decision: ActionDecision, person: Person) -> Action:
        """Record a person's decision about the exact content they were shown.

        Refusing what is approved and has not begun withdraws the approval, whoever gave it.
        """
        async with self._database.session() as session:
            job_id = await job_of(session, action_id)
            await require_job(session, person, job_id, Authority.APPROVE)
        limits = await self._policy.effective(job_id)
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.APPROVE, lock=True)
            row = await lock_action(session, action_id)
            if _is_repeat(row, decision, person):
                return await view(session, row, self._clock.now())
            # An approval can be taken back until a worker has begun to carry it out.
            withdrawing = row.status == ActionStatus.APPROVED and not decision.approve
            if row.status != ActionStatus.PROPOSED and not withdrawing:
                raise Conflict(_no_longer_open(row))
            if decision.fingerprint != row.fingerprint:
                raise Conflict(
                    "This is not the version you were shown. Reload it and decide again.",
                    fingerprint=row.fingerprint,
                )
            problem = await self._end_if_moot(session, job, row, decision, limits)
            if not problem:
                now = self._clock.now()
                row.exposure = [*row.exposure, *(await exposure_of(session, row)).lines(now)]
                row.status = ActionStatus.APPROVED if decision.approve else ActionStatus.DENIED
                row.decided_by, row.decided_by_id = person.name, person.id
                row.decided_at, row.guidance = now, decision.guidance
                row.expires_at = now + APPROVAL_LASTS if decision.approve else None
                await self._record.say(session, row, "action.decided", person.name)
                await self._record.wake(session, job, now, person.name)
            action = await view(session, row, self._clock.now())
        if problem:  # raised only now, so that the record of it is kept
            raise Conflict(problem)
        return action

    async def _end_if_moot(
        self,
        session: AsyncSession,
        job: JobRow,
        row: ActionRow,
        decision: ActionDecision,
        limits: EffectiveLimits,
    ) -> str:
        """Close a proposal that can no longer be decided, and say why."""
        now = self._clock.now()
        allowed, refused = for_action(limits, row.tool, row)
        if job.status in FINAL_STATUSES:
            status, reason = ActionStatus.VOIDED, "The job has ended."
        elif row.expires_at is not None and row.expires_at <= now:
            status, reason = ActionStatus.EXPIRED, "Nobody decided on it in time."
        elif decision.approve and allowed == Permission.DENY:
            status, reason = ActionStatus.VOIDED, refused
        elif decision.approve and (old := await too_old(session, row, limits, now)):
            status, reason = ActionStatus.VOIDED, old
        else:
            return ""
        await self._record.close(session, row, status, reason, now)
        await self._record.wake(session, job, now, "engine")
        return f"{reason} So this can no longer be decided."

    async def resolve(self, action_id: str, happened: bool, note: str, person: Person) -> Action:
        """A person says whether an `unknown` action happened."""
        if len(note) > _LONGEST_NOTE:
            raise Invalid(f"Keep the note under {_LONGEST_NOTE:,} characters.")
        async with self._database.session() as session:
            job_id = await job_of(session, action_id)
            job = await _require_say(session, person, job_id)
            row = await lock_action(session, action_id)
            status = ActionStatus.CONFIRMED if happened else ActionStatus.FAILED
            if row.status != ActionStatus.UNKNOWN:
                if row.status == status:
                    return await view(session, row, self._clock.now())
                raise Conflict(f"This is settled already: it is {row.status}. Reload the page.")
            found = "it happened" if happened else "it did not happen"
            receipt = f"{person.name} found that {found}. {note}".strip()
            now = self._clock.now()
            await self._record.finish(session, row, status, receipt, now, person.name)
            await self._record.wake(session, job, now, person.name)
            return await view(session, row, self._clock.now())


async def _require_say(session: AsyncSession, person: Person, job_id: str) -> JobRow:
    """Whoever may approve the job's actions or change the job may say what became of one."""
    try:
        return await require_job(session, person, job_id, Authority.APPROVE, lock=True)
    except Forbidden:
        return await require_job(session, person, job_id, Authority.CHANGE, lock=True)


def _is_repeat(row: ActionRow, decision: ActionDecision, person: Person) -> bool:
    """The same decision again, for example from a second click."""
    if row.decided_by_id != person.id or decision.fingerprint != row.fingerprint:
        return False
    if decision.approve:
        return row.status == ActionStatus.APPROVED or row.status in _RAN
    return row.status == ActionStatus.DENIED


def _no_longer_open(row: ActionRow) -> str:
    match row.status:
        case ActionStatus.VOIDED | ActionStatus.EXPIRED:
            return f"This can no longer be decided. {row.receipt}"
        case ActionStatus.DENIED:
            return f"{row.decided_by} already refused this."
    return f"{row.decided_by} already approved this. It is {row.status}."
