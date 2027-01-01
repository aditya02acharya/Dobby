"""The record of every effect outside the workspace.

An action is prepared by our code, fingerprinted, decided on, and carried out at most once from the
bytes that were fingerprinted. Nothing here depends on what the model says about it.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    Action,
    ActionDecision,
    ActionStatus,
    Permission,
    Person,
)
from dobby.core.canonical import sha256
from dobby.core.characters import show_hidden
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ActionRow

from .decisions import Decisions
from .executors import Executors
from .exposure import exposure_of, rows_of
from .figures import too_old
from .history import already, is_repeat, last_instruction, replaced_by
from .policy import Policy, for_action
from .proposal import as_repeat, canonical_action
from .records import (
    APPROVAL_LASTS,
    BY_LIMITS,
    INSTRUCTION_TAKEN_BACK,
    OPEN,
    PROPOSAL_LASTS,
    WIDER_LIMITS_ENDED,
    Recorder,
    is_by_limits,
    job_of,
    lock_action,
    lock_job,
    view,
)
from .replies import reply
from .runner import Runner

_MOST_OPEN = 20  # beyond this, people stop reading what they approve
_LONGEST_TEXT = 4_000


class Actions:
    """One approval, one execution, of exactly what was approved."""

    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        policy: Policy,
        executors: Executors,
    ) -> None:
        self._database = database
        self._clock = clock
        self._policy = policy
        self._executors = executors
        self._record = Recorder(events)
        self._decisions = Decisions(database, clock, policy, self._record)
        self._runner = Runner(database, clock, policy, executors, self._record)

    async def propose(
        self,
        job_id: str,
        tool: str,
        request: dict[str, Any],
        *,
        reason: str = "",
        terms: str = "",
        strand_id: str | None = None,
        replaces_id: str | None = None,
        once_more: bool | None = None,
        action_id: str | None = None,
        epoch: int | None = None,
    ) -> Action:
        """Record what the agent wants to do and find out whether it may.

        The verb, destination, title and preview come from the executor, not from the model.
        The result is `proposed` (a person must decide), `approved` (call `run`) or `denied`.
        Asking for the same thing twice returns the first record. What has happened is only
        proposed again when `once_more` says that it is meant; its title then says so, and a person
        always decides. Leave it out for a tool that cannot say. Pass
        `action_id=ctx.record_id("act")` so that a call repeated after a crash does too, and
        `epoch=ctx.epoch` so that a worker that lost the job proposes nothing.
        """
        if len(reason) > _LONGEST_TEXT or len(terms) > _LONGEST_TEXT:
            raise Invalid(f"Keep the reason and the terms under {_LONGEST_TEXT:,} characters each.")
        reason, terms = show_hidden(reason), show_hidden(terms)
        prepared = await self._executors.get(tool).prepare(job_id, request)
        canonical = canonical_action(tool, prepared, terms)
        limits = await self._policy.effective(job_id)
        allowed, refused = for_action(limits, tool, prepared)

        async with self._database.session() as session:
            job = await lock_job(session, job_id)
            if epoch is not None and job.epoch != epoch:
                raise Conflict("Another worker has taken this job over, so nothing was proposed.")
            if job.status in FINAL_STATUSES:
                raise Conflict("The job has ended, so nothing more can be proposed for it.")
            earlier = await rows_of(session, job_id)
            for row in earlier:
                if row.id == action_id:
                    return await view(session, row, self._clock.now())
            instructed_at = await last_instruction(session, job_id)
            if known := already(earlier, canonical, allowed, instructed_at, once_more=once_more):
                return await view(session, known, self._clock.now())
            replaced = replaced_by(earlier, tool, prepared, canonical, replaces_id)
            if is_repeat(earlier, tool, canonical):
                prepared = as_repeat(prepared)
                canonical = canonical_action(tool, prepared, terms)
            now = self._clock.now()
            if replaced is not None and replaced.status in OPEN:
                await self._record.close(
                    session, replaced, ActionStatus.VOIDED, "A new version replaced it.", now
                )
            elif sum(row.status == ActionStatus.PROPOSED for row in earlier) >= _MOST_OPEN:
                raise Conflict(
                    f"{_MOST_OPEN} actions already wait for a decision. Continue with other work, "
                    "or replace one of them."
                )
            row = ActionRow(
                job_id=job_id,
                tool=tool,
                verb=prepared.verb,
                title=prepared.title,
                destination=prepared.destination,
                destination_note=prepared.destination_note,
                terms=terms,
                canonical=canonical,
                fingerprint=sha256(canonical),
                attachments=[attachment.sha256 for attachment in prepared.attachments],
                preview=prepared.preview,
                reversible=prepared.reversible,
                reason=reason,
                strand_id=strand_id,
                replaces_id=replaced.id if replaced else None,
                proposed_at=now,
                expires_at=now + PROPOSAL_LASTS,
            )
            if action_id is not None:
                row.id = action_id
            session.add(row)
            await session.flush()
            await self._record.say(session, row, "action.proposed")
            old = await too_old(session, row, limits, now)
            if old and allowed != Permission.DENY:  # before anybody reads it in vain
                await self._record.close(session, row, ActionStatus.VOIDED, old, now)
            else:
                await self._decide_by_limits(session, row, allowed, refused)
            return await view(session, row, self._clock.now())

    async def _decide_by_limits(
        self, session: AsyncSession, row: ActionRow, allowed: Permission, refused: str
    ) -> None:
        """Refuse what is not permitted, and approve what needs no person. Both are recorded."""
        now = self._clock.now()
        exposure = await exposure_of(session, row)
        if allowed == Permission.DENY:
            row.status = ActionStatus.DENIED
            row.guidance = refused
        elif allowed == Permission.ALLOW and not exposure.must_ask:
            row.status = ActionStatus.APPROVED
            row.expires_at = now + APPROVAL_LASTS
        else:
            return
        row.decided_by, row.decided_at = BY_LIMITS, now
        row.exposure = exposure.lines(now)
        await self._record.say(session, row, "action.decided")

    async def decide(self, action_id: str, decision: ActionDecision, person: Person) -> Action:
        """Record a person's decision about the exact content they were shown."""
        return await self._decisions.decide(action_id, decision, person)

    async def run(self, action_id: str) -> Action:
        """Check everything again, use up the approval and carry it out. Never repeats an effect.

        Returns the action as it ended: `confirmed`, `failed`, `unknown`, `voided` or `expired`.
        It is `proposed` again when a person has to decide after all, and still `approved` while
        the job is paused. When another worker has already started it, returns it as it stands.
        """
        return await self._runner.run(action_id)

    async def reconcile(self, job_id: str) -> list[Action]:
        """After a crash: nobody knows whether what was executing happened. Look, never repeat.

        Call it whenever a worker takes over a job. Returns every action that was unsettled.
        """
        return await self._runner.reconcile(job_id)

    async def resolve(self, action_id: str, happened: bool, note: str, person: Person) -> Action:
        """A person says whether an `unknown` action happened."""
        return await self._decisions.resolve(action_id, happened, note, person)

    async def reconsider(self, job_id: str) -> list[Action]:
        """After limits changed: withdraw what is no longer permitted, and ask again where they
        now say so. Returns what changed."""
        limits = await self._policy.effective(job_id)
        changed = []
        async with self._database.session() as session:
            job = await lock_job(session, job_id)
            for row in await rows_of(session, job_id):
                if row.status not in OPEN:
                    continue
                (allowed, refused), now = for_action(limits, row.tool, row), self._clock.now()
                if allowed == Permission.DENY:
                    await self._record.close(session, row, ActionStatus.VOIDED, refused, now)
                    changed.append(await view(session, row, self._clock.now()))
                elif allowed == Permission.ASK and is_by_limits(row):
                    await self._record.ask_again(session, row, WIDER_LIMITS_ENDED, now)
                    changed.append(await view(session, row, self._clock.now()))
            if changed:
                await self._record.wake(session, job, self._clock.now(), "engine")
        return changed

    async def ask_again_since(self, session: AsyncSession, job_id: str, moment: datetime) -> None:
        """A person took back an instruction of that moment. Whatever was asked for since may rest
        on it, so an approval of it no longer counts. In the caller's transaction, which holds the
        lock on the job: nothing may be carried out in between."""
        for row in await rows_of(session, job_id):
            if row.status == ActionStatus.APPROVED and row.proposed_at >= moment:
                now = self._clock.now()
                await self._record.ask_again(session, row, INSTRUCTION_TAKEN_BACK, now)

    async def void_outdated(self, job_id: str) -> bool:
        """Before a person is asked: withdraw what would no longer be carried out as it stands,
        such as a file that was mended after it was proposed. Whether there was any."""
        async with self._database.session() as session:
            waiting = [
                row
                for row in await rows_of(session, job_id)
                if row.status == ActionStatus.PROPOSED and row.attachments
            ]
        outdated = {row.id: await self._runner.objection(row) for row in waiting}
        found = False
        async with self._database.session() as session:
            await lock_job(session, job_id)
            for row in await rows_of(session, job_id):
                if row.status == ActionStatus.PROPOSED and (reason := outdated.get(row.id)):
                    now = self._clock.now()
                    await self._record.close(session, row, ActionStatus.VOIDED, reason, now)
                    found = True
        return found

    async def void_open(self, job_id: str, reason: str) -> list[Action]:
        """The job ended or was cancelled, so nothing that waits may run any more."""
        async with self._database.session() as session:
            await lock_job(session, job_id)
            closed = [row for row in await rows_of(session, job_id) if row.status in OPEN]
            for row in closed:
                now = self._clock.now()
                await self._record.close(session, row, ActionStatus.VOIDED, reason, now)
            return [await view(session, row, self._clock.now()) for row in closed]

    async def expire(self) -> int:
        """Housekeeping: end what waited too long, and let its job continue. What a worker began
        and never finished becomes `unknown`, also when its job has ended and nobody takes it over.
        """
        await self._runner.give_up()
        async with self._database.session() as session:
            query = select(ActionRow.id, ActionRow.job_id).where(
                ActionRow.status.in_(OPEN), ActionRow.expires_at <= self._clock.now()
            )
            due = (await session.execute(query)).all()
        for action_id, job_id in due:
            async with self._database.session() as session:
                job = await lock_job(session, job_id)
                row = await lock_action(session, action_id)
                now = self._clock.now()
                if row.status not in OPEN or row.expires_at is None or row.expires_at > now:
                    continue
                reason = (
                    "Nobody decided on it in time."
                    if row.status == ActionStatus.PROPOSED
                    else "The approval was not used in time."
                )
                await self._record.close(session, row, ActionStatus.EXPIRED, reason, now)
                await self._record.wake(session, job, now, "engine")
        return len(due)

    async def of_job(self, job_id: str) -> list[Action]:
        """Every action of a job in the order proposed, with what each changed."""
        async with self._database.session() as session:
            now = self._clock.now()
            return [await view(session, row, now) for row in await rows_of(session, job_id)]

    async def job_of(self, action_id: str) -> str:
        async with self._database.session() as session:
            return await job_of(session, action_id)

    async def ready(self, job_id: str) -> list[str]:
        """Approved actions that nobody has carried out yet, oldest first. Pass each to `run`."""
        async with self._database.session() as session:
            rows = await rows_of(session, job_id)
        return [row.id for row in rows if row.status == ActionStatus.APPROVED]

    def reply(self, action: Action) -> str:
        """What the agent is told about an action, including what a person said about it."""
        return reply(action)

    async def close(self) -> None:
        """Let effects that are under way finish and be recorded."""
        await self._runner.close()
