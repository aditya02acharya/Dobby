"""Applying what people told a running job to do.

`Commands` has already ruled out what makes no sense and set aside what was overtaken. Here each
instruction takes effect at a step, and the step is recorded with it.
"""

from collections.abc import Sequence

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    CommandKind,
    CommandStatus,
    CommandTiming,
    JobStatus,
    Phase,
)
from dobby.jobs.state import is_final, move
from dobby.store.tables import CommandRow, JobRow, StrandRow
from dobby.store.tables.strands import StrandStatus

from .kit import Hold

MAX_REPAIRS = 2
_CANCELLED = "The job was cancelled."


async def urgent(hold: Hold) -> CommandKind | None:
    """An instruction that must not wait until the step has ended, if there is one."""
    async with hold.kit.database.session() as session:
        return await session.scalar(
            select(CommandRow.kind)
            .where(
                CommandRow.job_id == hold.job_id,
                CommandRow.status == CommandStatus.RECEIVED,
                or_(
                    CommandRow.kind.in_((CommandKind.CANCEL, CommandKind.PAUSE)),
                    CommandRow.timing == CommandTiming.NOW,
                ),
            )
            .order_by(CommandRow.at)
            .limit(1)
        )


async def apply(hold: Hold) -> bool:
    """Apply everything that has arrived. False when the job does not go on for now."""
    async with hold.write() as (session, job):
        waiting = await received(session, job.id)
        if not waiting:
            return not (is_final(job) or job.status == JobStatus.PAUSED)
        cancel = next((each for each in waiting if each.kind == CommandKind.CANCEL), None)
        if cancel is None:
            for command in waiting:
                await _apply_one(hold, session, job, command)
            changed_work = any(each.kind in _WORK for each in waiting)
            goes_on = not (is_final(job) or job.status == JobStatus.PAUSED)
    if cancel is not None:
        await _cancel(hold, cancel)
        return False
    if changed_work and goes_on:
        await hold.kit.checks.plan(hold.job_id)  # what was checked before may no longer count
    return goes_on


_WORK = (CommandKind.STEER, CommandKind.REVISE)


async def received(session: AsyncSession, job_id: str) -> Sequence[CommandRow]:
    rows = await session.scalars(
        select(CommandRow)
        .where(CommandRow.job_id == job_id, CommandRow.status == CommandStatus.RECEIVED)
        .order_by(CommandRow.at, CommandRow.id)
    )
    return rows.all()


async def _apply_one(hold: Hold, session: AsyncSession, job: JobRow, command: CommandRow) -> None:
    now = hold.kit.clock.now()
    match command.kind:
        case CommandKind.PAUSE if not is_final(job):
            await move(session, hold.kit.events, job, JobStatus.PAUSED, at=now, actor=command.by)
        case CommandKind.RESUME if job.status == JobStatus.PAUSED:
            await move(session, hold.kit.events, job, JobStatus.QUEUED, at=now, actor=command.by)
        case CommandKind.STEER | CommandKind.REVISE:
            if is_final(job):  # it arrived in the moment in which the job ended
                job.round += 1
                await move(
                    session, hold.kit.events, job, JobStatus.QUEUED, at=now, actor=command.by
                )
            await _more_work(hold, session, job)
        case CommandKind.FINISH if not is_final(job):
            if job.status == JobStatus.PAUSED:
                await move(
                    session, hold.kit.events, job, JobStatus.QUEUED, at=now, actor=command.by
                )
            job.repairs = MAX_REPAIRS  # they want what there is now
            await hold.enter(session, job, Phase.CHECK)
    await _mark_applied(hold, session, job, command)


async def _more_work(hold: Hold, session: AsyncSession, job: JobRow) -> None:
    job.repairs = 0
    job.progress_step = job.step
    job.stall_level = job.stall_step = 0
    job.stall = None
    if job.phase != Phase.TRIAGE:
        await hold.enter(session, job, Phase.WORK)


async def _mark_applied(
    hold: Hold, session: AsyncSession, job: JobRow, command: CommandRow
) -> None:
    command.status = CommandStatus.APPLIED
    command.applied_at, command.applied_at_step = hold.kit.clock.now(), job.step
    data = {"command_id": command.id, "kind": command.kind, "step": job.step}
    await hold.kit.events.append(session, job.id, "command.applied", data, command.by)


async def _cancel(hold: Hold, command: CommandRow) -> None:
    """The instruction stays in the inbox until the job has ended, so that a crash repeats this."""
    async with hold.write() as (session, job):
        final = is_final(job)
        await session.execute(
            update(StrandRow)
            .where(StrandRow.job_id == job.id, StrandRow.status == StrandStatus.RUNNING)
            .values(status=StrandStatus.STOPPED, finished_at=hold.kit.clock.now())
        )
    if not final:
        await hold.kit.actions.void_open(hold.job_id, _CANCELLED)
        await hold.kit.gate.cancel(hold.job_id, by=command.by)
    async with hold.write() as (session, job):
        for each in await received(session, job.id):
            if each.id == command.id:
                await _mark_applied(hold, session, job, each)
            else:
                each.status = CommandStatus.SUPERSEDED
