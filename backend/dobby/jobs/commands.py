"""Instructions from people: which are possible now, which overtake others, and what they wake.

A worker that is acting on the job applies an instruction itself, between two steps or at once.
When no worker holds the job, pausing and resuming take effect here, so that they work even while
the worker is down. Everything else puts a waiting job back in the queue to be dealt with.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    Command,
    CommandCreate,
    CommandKind,
    CommandStatus,
    JobStatus,
    Person,
    Phase,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid
from dobby.organisation.access import Authority, require_job
from dobby.sources.materials import Materials
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ClauseRow, CommandRow, DeliverableRow, JobRow
from dobby.store.tables.jobs import RULES_VERSION

from .state import held_by_worker, is_final, move

_NEEDS_TEXT = {CommandKind.STEER, CommandKind.REVISE}
# Which waiting instructions a new one makes pointless. Stopping also overtakes those about work
# that will not happen any more. What `_require_possible` refuses needs no entry.
_OVERTAKES = {
    CommandKind.RESUME: frozenset({CommandKind.PAUSE}),
    CommandKind.FINISH: frozenset({CommandKind.PAUSE, CommandKind.STEER, CommandKind.REVISE}),
    CommandKind.CANCEL: frozenset(CommandKind),
}
# In the contract already, and nothing does it yet. Taking such a wish and forgetting it is worse
# than refusing it. Package R2a of the plan for rounds takes this out.
_NOT_YET = {"strand_id", "limits", "model", "review_model", "from_round", "keep", "releases"}


class Commands:
    def __init__(
        self, database: Database, events: EventLog, clock: Clock, materials: Materials
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._materials = materials

    async def send(self, job_id: str, wanted: CommandCreate, person: Person) -> Command:
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            return await self.send_within(session, job, wanted, person)

    async def send_within(
        self, session: AsyncSession, job: JobRow, wanted: CommandCreate, person: Person
    ) -> Command:
        """The same as part of a larger change: the caller holds the lock on `job`."""
        waiting = list(await session.scalars(_inbox(job.id)))
        _require_possible(job, wanted, waiting)
        await _require_targets(session, job.id, wanted)
        last = await session.scalar(
            select(func.max(CommandRow.number)).where(CommandRow.job_id == job.id)
        )
        now = self._clock.now()
        for overtaken in waiting:
            if overtaken.kind in _OVERTAKES.get(wanted.kind, frozenset()):
                overtaken.status = CommandStatus.SUPERSEDED
        command = CommandRow(
            job_id=job.id,
            number=(last or 0) + 1,
            # A revision is only possible after the end, and opens the next round.
            round=job.round + (wanted.kind == CommandKind.REVISE),
            kind=wanted.kind,
            timing=wanted.timing,
            text=wanted.text.strip(),
            clause_id=wanted.clause_id,
            deliverable_id=wanted.deliverable_id,
            passage=wanted.passage,
            places=[place.model_dump(mode="json") for place in wanted.places],
            by=person.name,
            person_id=person.id,
            at=now,
        )
        session.add(command)
        command.materials_added = await self._materials.add(
            session, job, wanted.materials, person, command_id=command.id
        )
        job.updated_at = now
        data = {"command_id": command.id, "kind": command.kind}
        await self._events.append(session, job.id, "command.received", data, person.name)
        # A worker that still holds a paused job is only letting go of it, and applies nothing.
        if job.status == JobStatus.PAUSED or not held_by_worker(job, now):
            await self._apply_without_worker(session, job, command, now, person)
        elif wanted.kind == CommandKind.RESUME:
            # The pause it takes back had not happened yet, so there is nothing left to do.
            await self._applied(session, job, command, now, person)
        return Command.model_validate(command)

    async def _apply_without_worker(
        self, session: AsyncSession, job: JobRow, command: CommandRow, now: datetime, by: Person
    ) -> None:
        async def go(status: JobStatus) -> None:
            job.epoch += 1  # a worker that lost the job without noticing must not act on it
            job.lease_owner = job.lease_until = job.wake_at = None
            job.activity = f"Paused by {by.name}." if status == JobStatus.PAUSED else ""
            await move(session, self._events, job, status, at=now, actor=by.name)

        match command.kind:
            case CommandKind.PAUSE:
                await go(JobStatus.PAUSED)
            case CommandKind.RESUME:
                if job.status == JobStatus.PAUSED:
                    await go(JobStatus.QUEUED)
            case CommandKind.REVISE:
                _reopen(job)
                await go(JobStatus.QUEUED)
                return
            case CommandKind.STEER if job.status == JobStatus.PAUSED:
                return  # it stays paused, and reads this when it resumes
            case _:
                await go(JobStatus.QUEUED)
                return
        await self._applied(session, job, command, now, by)

    async def _applied(
        self, session: AsyncSession, job: JobRow, command: CommandRow, now: datetime, by: Person
    ) -> None:
        command.status = CommandStatus.APPLIED
        command.applied_at, command.applied_at_step = now, job.step
        data = {"command_id": command.id, "kind": command.kind, "step": job.step}
        await self._events.append(session, job.id, "command.applied", data, by.name)


def _inbox(job_id: str) -> Select[CommandRow]:
    return (
        select(CommandRow)
        .where(CommandRow.job_id == job_id, CommandRow.status == CommandStatus.RECEIVED)
        .order_by(CommandRow.at)
    )


def _reopen(job: JobRow) -> None:
    """Another round, with everything found so far. The instruction itself is read by the engine."""
    job.phase = Phase.WORK
    job.round += 1
    job.rules_version = RULES_VERSION
    job.repairs = 0
    job.stall = None
    job.progress_step = job.step
    job.headline = ""
    job.unlikely_to_fit = None


def _require_possible(job: JobRow, wanted: CommandCreate, waiting: Sequence[CommandRow]) -> None:
    kind = wanted.kind
    pending = {command.kind for command in waiting}
    if unknown := wanted.model_dump(include=_NOT_YET, exclude_defaults=True):
        raise Invalid(f"Dobby cannot do this yet: {', '.join(unknown)}. Leave it out.")
    if kind in _NEEDS_TEXT and not wanted.text.strip():
        raise Invalid("Say what should change.")
    if kind not in _NEEDS_TEXT and (wanted.materials or wanted.places):
        raise Invalid("Only an instruction or a revision can bring files or point at something.")
    if CommandKind.CANCEL in pending:  # also in the moment between the end and its last record
        raise Conflict("This job is being cancelled. Try again in a moment.")
    if is_final(job):
        if kind != CommandKind.REVISE:
            raise Conflict("This job has ended. Send a revision to continue it.", status=job.status)
        return
    paused = job.status == JobStatus.PAUSED
    match kind:
        case CommandKind.REVISE:
            raise Conflict("This job is still under way. Send an instruction instead.")
        case CommandKind.PAUSE if paused or CommandKind.PAUSE in pending:
            raise Conflict("This job is already paused, or pauses after its current step.")
        case CommandKind.PAUSE if CommandKind.FINISH in pending:
            raise Conflict("This job is already finishing.")
        case CommandKind.RESUME if not paused and CommandKind.PAUSE not in pending:
            raise Conflict("This job is not paused.")
        case CommandKind.FINISH if CommandKind.FINISH in pending:
            raise Conflict("This job is already finishing.")


async def _require_targets(session: AsyncSession, job_id: str, wanted: CommandCreate) -> None:
    for target, row in ((wanted.clause_id, ClauseRow), (wanted.deliverable_id, DeliverableRow)):
        if target is None:
            continue
        found = await session.scalar(select(row.id).where(row.id == target, row.job_id == job_id))
        if found is None:
            raise Invalid("The marked line or file is no longer part of this job. Mark it again.")
