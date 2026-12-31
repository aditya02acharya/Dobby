"""Instructions from people: which are possible now, which overtake others, and what they wake.

A worker that is acting on the job applies an instruction itself, between two steps or at once.
When no worker holds the job, pausing and resuming take effect here, so that they work even while
the worker is down. Everything else puts a waiting job back in the queue to be dealt with.
"""

from collections.abc import Collection, Sequence
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.ledger import Actions
from dobby.checks import Checks
from dobby.contract import (
    Command,
    CommandCreate,
    CommandEdit,
    CommandKind,
    CommandStatus,
    CommandTiming,
    JobStatus,
    Person,
    Phase,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.organisation.access import Authority, require_job
from dobby.sources.materials import Materials
from dobby.store.events import EventLog
from dobby.store.job_state import NEXT_RUN, held_by_worker, is_final, move
from dobby.store.session import Database
from dobby.store.tables import (
    ClauseRow,
    CommandRow,
    DeliverableRow,
    JobRow,
    LockedPassageRow,
    StrandRow,
)

from .accepted import accept_no_longer
from .agreement import take_back_lines
from .command_view import command_of
from .instructions import INSTRUCTIONS
from .rounds import Rounds, RoundTerms, refuse_terms, require_earlier
from .snapshots import round_of

# Which waiting instructions a new one makes pointless. Stopping also overtakes those about work
# that will not happen any more. What `_require_possible` refuses needs no entry.
_OVERTAKES = {
    CommandKind.RESUME: frozenset({CommandKind.PAUSE}),
    CommandKind.FINISH: frozenset({CommandKind.PAUSE, CommandKind.STEER, CommandKind.REVISE}),
    CommandKind.CANCEL: frozenset(CommandKind),
}
_SAME_TERMS = RoundTerms()


class Commands:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        materials: Materials,
        rounds: Rounds,
        actions: Actions,
        checks: Checks,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._materials = materials
        self._rounds = rounds
        self._actions = actions
        self._checks = checks

    # --- Saying something --------------------------------------------------------

    async def send(self, job_id: str, wanted: CommandCreate, person: Person) -> Command:
        _require_sense(wanted)
        opens = wanted.kind == CommandKind.REVISE
        terms = await self._rounds.vet(job_id, wanted, person) if opens else _SAME_TERMS
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            return await self.send_within(session, job, wanted, person, terms)

    async def send_within(
        self,
        session: AsyncSession,
        job: JobRow,
        wanted: CommandCreate,
        person: Person,
        terms: RoundTerms = _SAME_TERMS,
    ) -> Command:
        """The same as part of a larger change: the caller holds the lock on `job`."""
        return await self._send(session, job, wanted, person, person.name, terms)

    async def stop(self, session: AsyncSession, job: JobRow, person: Person) -> None:
        """Cancel it now, unless that has been asked for already. The caller holds the lock."""
        cancelling = select(CommandRow.id).where(
            CommandRow.job_id == job.id,
            CommandRow.kind == CommandKind.CANCEL,
            CommandRow.status == CommandStatus.RECEIVED,
        )
        if await session.scalar(cancelling) is None:
            stop = CommandCreate(kind=CommandKind.CANCEL, timing=CommandTiming.NOW)
            await self.send_within(session, job, stop, person)

    async def finish_for_the_next_run(self, session: AsyncSession, job: JobRow) -> None:
        """No person says this: the next occasion of the same standing work has come. The caller
        holds the lock on `job`."""
        finish = CommandCreate(kind=CommandKind.FINISH)
        await self._send(session, job, finish, None, NEXT_RUN, _SAME_TERMS)

    async def _send(
        self,
        session: AsyncSession,
        job: JobRow,
        wanted: CommandCreate,
        person: Person | None,
        by: str,
        terms: RoundTerms,
    ) -> Command:
        if wanted.kind == CommandKind.REVISE and not is_final(job):
            refuse_terms(wanted)
            wanted = wanted.model_copy(update={"kind": CommandKind.STEER})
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
            round=job.round,
            kind=wanted.kind,
            timing=wanted.timing,
            text=wanted.text.strip(),
            clause_id=wanted.clause_id,
            deliverable_id=wanted.deliverable_id,
            passage=wanted.passage,
            places=[place.model_dump(mode="json") for place in wanted.places],
            by=by,
            person_id=person.id if person else None,
            at=now,
            strand_id=wanted.strand_id,
            releases=wanted.releases,
            keep=wanted.keep,
        )
        session.add(command)
        await session.flush()
        data = {"command_id": command.id, "kind": command.kind}
        await self._events.append(session, job.id, "command.received", data, by)
        if wanted.kind == CommandKind.REVISE:
            back_to = wanted.from_round
            await self._rounds.open(session, job, command, terms, from_round=back_to)
        elif wanted.keep == "earlier":
            await require_earlier(session, job)
        elif command.clause_id:
            await accept_no_longer(session, [command.clause_id])
        if person is not None:
            command.materials_added = await self._materials.add(
                session, job, wanted.materials, person, command_id=command.id
            )
        job.updated_at = now
        # A worker that still holds a paused or ended job is only letting go of it, and applies
        # nothing.
        at_rest = job.status == JobStatus.PAUSED or is_final(job)
        if at_rest or not held_by_worker(job, now):
            await self._apply_without_worker(session, job, command, now, by)
        elif wanted.kind == CommandKind.RESUME:
            # The pause it takes back had not happened yet, so there is nothing left to do.
            await self._applied(session, job, command, now, by)
        await session.flush()
        return await command_of(session, command)

    # --- Saying what it still counts for ------------------------------------------

    async def change(
        self, job_id: str, command_id: str, wanted: CommandEdit, person: Person
    ) -> Command:
        """Take an instruction back, or say that the brief covers it. Both can be undone. In a job
        that has ended, this prepares the next round and leaves the result as it is."""
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            command = await session.get(CommandRow, command_id)
            if command is None or command.job_id != job_id or command.kind not in INSTRUCTIONS:
                raise NotFound("There is no such instruction. Reload the job.")
            if command.status == CommandStatus.SUPERSEDED:
                raise Conflict("This instruction was overtaken before anybody followed it.")
            now = self._clock.now()
            if wanted.covered is not None and wanted.covered != bool(command.covered_by):
                command.covered_by = person.name if wanted.covered else None
                data = {"command_id": command.id, "covered": wanted.covered}
                await self._events.append(session, job_id, "command.covered", data, person.name)
            taken_back = command.withdrawn_at is not None
            changed = wanted.withdrawn is not None and wanted.withdrawn != taken_back
            if changed:
                await self._withdraw(session, job, command, bool(wanted.withdrawn), person, now)
            job.updated_at = now
            still_works = not is_final(job)
            await session.flush()
            result = await command_of(session, command)
        if changed and still_works:
            await self._checks.plan(job_id)
        return result

    async def _withdraw(
        self,
        session: AsyncSession,
        job: JobRow,
        command: CommandRow,
        withdrawn: bool,
        person: Person,
        now: datetime,
    ) -> None:
        if withdrawn:
            command.status = CommandStatus.WITHDRAWN
            command.withdrawn_at, command.withdrawn_by = now, person.name
        else:
            ended = (await round_of(session, job)).closed_at if is_final(job) else None
            since_the_end = ended and command.withdrawn_at and command.withdrawn_at >= ended
            if not since_the_end:  # otherwise the result was made with it, and still is
                command.seen_at_step = command.lines_read_at = None  # as if it were said now
            was_read = command.applied_at is not None
            command.status = CommandStatus.APPLIED if was_read else CommandStatus.RECEIVED
            command.withdrawn_at = command.withdrawn_by = None
        data = {"command_id": command.id, "withdrawn": withdrawn}
        await self._events.append(session, job.id, "command.withdrawn", data, person.name)
        if is_final(job):
            return  # its result was checked with this instruction; `Rounds.open` does the rest
        if withdrawn:
            await take_back_lines(session, self._events, job, [command.id], person.name, now)
            await self._actions.ask_again_since(session, job.id, command.at)
        if job.status == JobStatus.WAITING:
            await move(session, self._events, job, JobStatus.QUEUED, at=now, actor=person.name)

    async def _apply_without_worker(
        self, session: AsyncSession, job: JobRow, command: CommandRow, now: datetime, by: str
    ) -> None:
        async def go(status: JobStatus) -> None:
            job.epoch += 1  # a worker that lost the job without noticing must not act on it
            job.lease_owner = job.lease_until = job.wake_at = None
            job.activity = f"Paused by {by}." if status == JobStatus.PAUSED else ""
            await move(session, self._events, job, status, at=now, actor=by)

        match command.kind:
            case CommandKind.PAUSE:
                await go(JobStatus.PAUSED)
            case CommandKind.RESUME:
                if job.status == JobStatus.PAUSED:
                    await go(JobStatus.QUEUED)
            case CommandKind.REVISE if not _asks_for_work(command):
                job.phase = Phase.CHECK  # what was there before only has to be looked at again
                await go(JobStatus.QUEUED)
            case CommandKind.STEER if job.status == JobStatus.PAUSED:
                return  # it stays paused, and reads this when it resumes
            case _:
                await go(JobStatus.QUEUED)
                return
        await self._applied(session, job, command, now, by)

    async def _applied(
        self, session: AsyncSession, job: JobRow, command: CommandRow, now: datetime, by: str
    ) -> None:
        command.status = CommandStatus.APPLIED
        command.applied_at, command.applied_at_step = now, job.step
        data = {"command_id": command.id, "kind": command.kind, "step": job.step}
        await self._events.append(session, job.id, "command.applied", data, by)


def _inbox(job_id: str) -> Select[CommandRow]:
    return (
        select(CommandRow)
        .where(CommandRow.job_id == job_id, CommandRow.status == CommandStatus.RECEIVED)
        .order_by(CommandRow.at)
    )


def _asks_for_work(command: CommandRow) -> bool:
    """Not when somebody only goes back to an earlier round."""
    return bool(command.text or command.materials_added or command.places)


def _require_sense(wanted: CommandCreate) -> None:
    """What can be said about an instruction without knowing its job."""
    kind = wanted.kind
    says = kind in INSTRUCTIONS
    if says and not wanted.text.strip() and wanted.from_round is None:
        raise Invalid("Say what should change.")
    if not says and (wanted.materials or wanted.places or wanted.releases):
        raise Invalid("Only an instruction or a revision can bring files or point at something.")
    if wanted.strand_id and kind != CommandKind.STEER:
        raise Invalid("Only an instruction can be for one assistant.")
    terms = (wanted.limits, wanted.model, wanted.review_model, wanted.from_round)
    if kind != CommandKind.REVISE and any(each is not None for each in terms):
        raise Invalid("Only a new round can have limits and models of its own, or go back.")
    known = ("now", "earlier") if kind == CommandKind.CANCEL else ("now",)
    if wanted.keep not in known:
        raise Invalid("Only stopping a job can keep the result of the round before.")


def _require_possible(job: JobRow, wanted: CommandCreate, waiting: Sequence[CommandRow]) -> None:
    kind = wanted.kind
    pending = {command.kind for command in waiting}
    if CommandKind.CANCEL in pending:  # also in the moment between the end and its last record
        raise Conflict("This job is being cancelled. Try again in a moment.")
    if is_final(job):
        if kind != CommandKind.REVISE:
            raise Conflict("This job has ended. Send a revision to continue it.", status=job.status)
        return
    paused = job.status == JobStatus.PAUSED
    match kind:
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
    if wanted.strand_id is not None:
        strand = select(StrandRow.id).where(
            StrandRow.id == wanted.strand_id, StrandRow.job_id == job_id
        )
        if await session.scalar(strand) is None:
            raise Invalid("There is no such assistant in this job. Reload the job.")
    await _require_locks(session, job_id, wanted.releases)


async def _require_locks(session: AsyncSession, job_id: str, ids: Collection[str]) -> None:
    fixed = await session.scalars(
        select(LockedPassageRow.id)
        .join(DeliverableRow, DeliverableRow.id == LockedPassageRow.deliverable_id)
        .where(DeliverableRow.job_id == job_id, LockedPassageRow.id.in_(ids))
    )
    if set(ids) - set(fixed):
        raise Invalid("One of the fixed passages is not fixed any more. Reload the job.")
