"""Carrying out approved actions, at most once each."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    Action,
    ActionStatus,
    CommandKind,
    CommandStatus,
    EffectiveLimits,
    JobStatus,
    Permission,
    Person,
)
from dobby.core.characters import show_hidden
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, DobbyError, Forbidden, NotFound
from dobby.organisation.access import Authority, require_job
from dobby.store.session import Database
from dobby.store.tables import ActionRow, CommandRow, JobRow, PersonRow

from .executors import EffectFailed, EffectUnknown, Executor, Executors, Finding, Order
from .exposure import exposure_of, rows_of
from .figures import too_old
from .policy import Policy, for_action
from .proposal import Altered, has_same_effect, read_order, signs_in
from .records import (
    WIDER_LIMITS_ENDED,
    Recorder,
    is_by_limits,
    job_of,
    lock_action,
    lock_job,
    view,
)

log = logging.getLogger(__name__)

_LONGEST_EFFECT = 600.0  # seconds, over and above the timeouts of each executor
_RECORDING_ATTEMPTS = 5
_GIVEN_UP = timedelta(minutes=20)  # well over the time for an effect and for recording it
_LONGEST_RECEIPT = 4_000
_MAY_HAVE_HAPPENED = frozenset(
    {ActionStatus.EXECUTING, ActionStatus.CONFIRMED, ActionStatus.UNKNOWN}
)


@dataclass(frozen=True)
class _Result:
    status: ActionStatus
    receipt: str


class Runner:
    def __init__(
        self,
        database: Database,
        clock: Clock,
        policy: Policy,
        executors: Executors,
        record: Recorder,
    ) -> None:
        self._database = database
        self._clock = clock
        self._policy = policy
        self._executors = executors
        self._record = record
        self._under_way: dict[str, asyncio.Task[None]] = {}

    async def run(self, action_id: str) -> Action:
        """See `Actions.run`."""
        async with self._database.session() as session:
            row = await _find(session, action_id)
        if row.status == ActionStatus.PROPOSED:
            raise Conflict("Nobody has approved this action yet.")
        # Whoever asks while it is being carried out here waits for the same effect.
        task = self._under_way.get(action_id)
        if task is None and row.status == ActionStatus.APPROVED:
            task = asyncio.create_task(self._carry_out(row))
            self._under_way[action_id] = task
            task.add_done_callback(lambda _: self._under_way.pop(action_id))
        if task is not None:
            # Stopping the job must not leave an effect half done and unrecorded, so the task goes
            # on when the caller is cancelled. It includes the claim: once `executing` is stored,
            # somebody has to go through with it.
            await asyncio.shield(task)
        return await self._read(action_id)

    async def _carry_out(self, row: ActionRow) -> None:
        order = await self._claim(row)
        if order is not None:
            await self._perform(self._executors.get(row.tool), order)

    async def reconcile(self, job_id: str) -> list[Action]:
        """See `Actions.reconcile`."""
        unsettled = {ActionStatus.EXECUTING, ActionStatus.UNKNOWN}
        async with self._database.session() as session:
            await lock_job(session, job_id)
            found = [row for row in await rows_of(session, job_id) if row.status in unsettled]
            found = [row for row in found if row.id not in self._under_way]
            for row in found:
                if row.status == ActionStatus.EXECUTING:
                    receipt = "Dobby stopped while this was being carried out."
                    now = self._clock.now()
                    await self._record.finish(session, row, ActionStatus.UNKNOWN, receipt, now)
        for row in found:
            settled = await self._look(row)
            if settled is not None:
                await self._save(row.id, settled)
        return [await self._read(row.id) for row in found]

    async def give_up(self) -> None:
        """Settle what has been `executing` for longer than it can take. Normally the next worker
        on the job does that at once."""
        async with self._database.session() as session:
            query = select(ActionRow.job_id).where(
                ActionRow.status == ActionStatus.EXECUTING,
                ActionRow.started_at < self._clock.now() - _GIVEN_UP,
            )
            job_ids = set(await session.scalars(query))
        for job_id in job_ids:
            await self.reconcile(job_id)

    async def close(self) -> None:
        await asyncio.gather(*self._under_way.values(), return_exceptions=True)

    async def objection(self, row: ActionRow) -> str | None:
        """Why it would not be carried out as it stands, for a reason that more time only adds."""
        return (await self._read_order(row))[1]

    async def _read_order(self, row: ActionRow) -> tuple[Order | None, str | None]:
        try:
            order = read_order(row)
        except Altered as error:
            return None, error.message
        return order, await self._executors.get(row.tool).objection(order)

    async def _claim(self, row: ActionRow) -> Order | None:
        """Use up the approval, or close the action when it no longer counts.

        What needs the network or its own transaction is asked first. The rest is checked while
        the row is locked, and `executing` is committed before anything happens outside.
        """
        limits = await self._policy.effective(row.job_id)
        order, objection = await self._read_order(row)
        async with self._database.session() as session:
            job = await lock_job(session, row.job_id)
            row = await lock_action(session, row.id)
            if row.status != ActionStatus.APPROVED or await _is_on_hold(session, job):
                return None  # another worker has it, or it waits for the job to go on
            now = self._clock.now()
            if row.expires_at is not None and row.expires_at <= now:
                reason = "The approval was not used in time."
                await self._record.close(session, row, ActionStatus.EXPIRED, reason, now)
                return None
            # A record that was altered is not read any further.
            reason = objection or await self._void_reason(session, job, row, limits)
            if reason or order is None:
                await self._record.close(session, row, ActionStatus.VOIDED, reason, now)
                return None
            if why := await self._ask_reason(session, job, row, limits):
                await self._record.ask_again(session, row, why, now)
                return None
            row.status = ActionStatus.EXECUTING
            row.started_at = now
            await self._record.say(session, row, "action.started")
            return order

    async def _void_reason(
        self, session: AsyncSession, job: JobRow, row: ActionRow, limits: EffectiveLimits
    ) -> str:
        if job.status in FINAL_STATUSES or await _has_command(session, job, CommandKind.CANCEL):
            return "The job has ended or is being cancelled."
        allowed, refused = for_action(limits, row.tool, row)
        if allowed == Permission.DENY:
            return refused
        return await too_old(session, row, limits, self._clock.now())

    async def _ask_reason(
        self, session: AsyncSession, job: JobRow, row: ActionRow, limits: EffectiveLimits
    ) -> str:
        """Why a person has to decide on the same content after all."""
        if is_by_limits(row):
            if for_action(limits, row.tool, row)[0] != Permission.ALLOW:
                return WIDER_LIMITS_ENDED
            if (await exposure_of(session, row)).must_ask:
                return (
                    "What the job has read or assumed since then means that a person has to decide."
                )
            return ""
        approver = await session.get(PersonRow, row.decided_by_id) if row.decided_by_id else None
        if approver is not None:
            try:
                person = Person.model_validate(approver)
                await require_job(session, person, job.id, Authority.APPROVE)
            except Forbidden, NotFound:
                approver = None
        if approver is None:
            return f"{row.decided_by} approved this earlier and may no longer do so."
        if await _was_done_since(session, row):
            return "The same was done after this was approved."
        return ""

    async def _perform(self, executor: Executor, order: Order) -> None:
        """The effect itself, once, and a record of how it ended."""
        try:
            async with asyncio.timeout(_LONGEST_EFFECT):
                receipt = await executor.execute(order)
            result = _Result(ActionStatus.CONFIRMED, receipt)
        except EffectFailed as error:
            result = _Result(ActionStatus.FAILED, error.message)
        except Exception as error:
            if not isinstance(error, EffectUnknown):
                log.exception("An action ended in a way nobody planned for")
            message = (
                error.message if isinstance(error, DobbyError) else "It stopped without an answer."
            )
            result = _Result(ActionStatus.UNKNOWN, message)
        await self._save(order.action_id, result)
        if result.status == ActionStatus.UNKNOWN:
            async with self._database.session() as session:
                row = await _find(session, order.action_id)
            if settled := await self._look(row):
                await self._save(order.action_id, settled)

    async def _look(self, row: ActionRow) -> _Result | None:
        """Ask the executor whether it happened. It looks without doing it again."""
        try:
            async with asyncio.timeout(_LONGEST_EFFECT):
                found = await self._executors.get(row.tool).verify(read_order(row))
        except Exception:  # not finding out leaves things as they are
            log.warning("Could not verify an action", exc_info=True, extra={"action": row.id})
            return None
        match found.finding:
            case Finding.HAPPENED:
                return _Result(ActionStatus.CONFIRMED, found.detail)
            case Finding.DID_NOT_HAPPEN:
                return _Result(ActionStatus.FAILED, found.detail)
            case Finding.CANNOT_TELL if found.detail and found.detail not in row.receipt:
                return _Result(ActionStatus.UNKNOWN, f"{row.receipt} {found.detail}")
        return None

    async def _save(self, action_id: str, result: _Result) -> None:
        """Write down what became of it. If the database is away, wait for it for a while: until
        this is stored, nobody can know."""
        for attempt in range(1, _RECORDING_ATTEMPTS + 1):
            try:
                await self._save_once(action_id, result)
            except SQLAlchemyError:
                log.exception(
                    "Could not record the result of an action",
                    extra={"action": action_id, "status": result.status, "attempt": attempt},
                )
                await self._clock.sleep(2.0**attempt)
            else:
                return

    async def _save_once(self, action_id: str, result: _Result) -> None:
        async with self._database.session() as session:
            job = await lock_job(session, await job_of(session, action_id))
            row = await lock_action(session, action_id)
            # Another worker may have marked it `unknown` meanwhile; we know better. A person who
            # has settled it has the last word.
            if row.status not in {ActionStatus.EXECUTING, ActionStatus.UNKNOWN}:
                return
            # A receipt quotes the other side, which may hide something in it.
            receipt = show_hidden(result.receipt)[:_LONGEST_RECEIPT]
            job.read_untrusted = True  # because the agent reads the receipt
            job.read_private = job.read_private or signs_in(row)
            await self._record.finish(session, row, result.status, receipt, self._clock.now())

    async def _read(self, action_id: str) -> Action:
        async with self._database.session() as session:
            return await view(session, await _find(session, action_id), self._clock.now())


async def _find(session: AsyncSession, action_id: str) -> ActionRow:
    await job_of(session, action_id)  # raises when there is none
    return await session.get_one(ActionRow, action_id)


async def _was_done_since(session: AsyncSession, row: ActionRow) -> bool:
    """Two that were open side by side: whoever said yes to this one did not know of the other."""
    return any(
        other.id != row.id
        and other.status in _MAY_HAVE_HAPPENED
        and (
            other.finished_at is None
            or row.decided_at is None
            or other.finished_at > row.decided_at
        )
        and has_same_effect(other, row.canonical)
        for other in await rows_of(session, row.job_id)
    )


async def _is_on_hold(session: AsyncSession, job: JobRow) -> bool:
    return job.status == JobStatus.PAUSED or await _has_command(session, job, CommandKind.PAUSE)


async def _has_command(session: AsyncSession, job: JobRow, kind: CommandKind) -> bool:
    """An instruction that has arrived counts, even if the engine has not applied it yet."""
    query = select(CommandRow.id).where(
        CommandRow.job_id == job.id,
        CommandRow.kind == kind,
        CommandRow.status == CommandStatus.RECEIVED,
    )
    return await session.scalar(query.limit(1)) is not None
