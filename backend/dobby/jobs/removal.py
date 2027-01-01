"""Deleting a job, by a person or because it was kept long enough.

Rows that belong to a job go with it. What people kept from it stays, without its evidence.
File contents follow within a day (`store.garbage`) and the job's workspace within minutes
(`jobs.workspaces`). What a job cost stays in the total of its day.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, delete, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from dobby.budget.ledger import Budget
from dobby.contract import (
    FINAL_STATUSES,
    ActionStatus,
    Person,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.organisation.access import Authority, require_job
from dobby.organisation.preferences import Preferences
from dobby.sources.files import Files
from dobby.store.events import EventLog
from dobby.store.job_state import held_by_worker, is_final
from dobby.store.session import Database
from dobby.store.tables import (
    ActionRow,
    AskAnswerRow,
    FileRow,
    JobFileRow,
    JobRow,
    KeptRow,
    StandingWorkRow,
    SuggestionRow,
    TriggerDeliveryRow,
)

from .commands import Commands

log = logging.getLogger(__name__)

_UNFINISHED = (ActionStatus.EXECUTING, ActionStatus.UNKNOWN)
_LOOSE_FILES_KEPT = timedelta(days=30)  # by then no open page still has a draft with them
_BATCH = 100
_MOST_FILES = 10_000  # in one go, the rest the next time: one statement cannot name any number


class Removal:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        files: Files,
        budget: Budget,
        commands: Commands,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._files = files
        self._budget = budget
        self._commands = commands

    async def delete(self, job_id: str, person: Person) -> None:
        """Delete a job with everything it holds.

        A job that a worker is acting on is stopped first, so that what it has under way is
        settled and counted, and is deleted as soon as that is done (`finish_deletions`). Deleting
        it under the worker would leave money held for a call that nobody settles any more.
        """
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE)
            held = _in_use(job, self._clock.now())
        if not held:
            await self._budget.recover(job_id)
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            await _require_settled_actions(session, job_id)
            if _in_use(job, self._clock.now()):
                await self._stop_first(session, job, person)
            else:
                await self._remove(session, job, person.name)

    async def expire(self) -> int:
        """Delete finished jobs older than the organisation keeps them, and files nobody used.

        A job with an action whose result is unknown is kept until a person has settled that.
        """
        now = self._clock.now()
        await self._forget_loose_files()
        days = (await self._preferences.get()).organisation.job_retention_days
        if days is None:
            return 0
        count = await self._remove_all(JobRow.finished_at < now - timedelta(days=days))
        if count:
            log.info("Deleted jobs past their retention period", extra={"jobs": count})
        return count

    async def finish_deletions(self) -> int:
        """Delete the jobs that had to be stopped first, now that they have ended."""
        return await self._remove_all(JobRow.delete_when_ended_by.is_not(None))

    async def _stop_first(self, session: AsyncSession, job: JobRow, person: Person) -> None:
        job.delete_when_ended_by = person.name
        await self._commands.stop(session, job, person)

    async def _remove_all(self, which: ColumnElement[bool]) -> int:
        """Ended jobs that fit, a batch at a time, except those with an unsettled action."""
        unfinished = exists().where(
            ActionRow.job_id == JobRow.id, ActionRow.status.in_(_UNFINISHED)
        )
        ended = (
            select(JobRow)
            .where(JobRow.status.in_(FINAL_STATUSES), which, ~unfinished)
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        async with self._database.session() as session:
            jobs = list(await session.scalars(ended))
            for job in jobs:
                await self._remove(session, job, job.delete_when_ended_by or "retention")
        return len(jobs)

    async def _remove(self, session: AsyncSession, job: JobRow, actor: str) -> None:
        await self._files.release(session, job.id)
        # A suggestion nobody answered is only a guess about this job. What somebody kept, or did
        # not want, stays, without the words of the job that led to it.
        suggested = SuggestionRow.job_id == job.id
        await session.execute(delete(SuggestionRow).where(suggested, ~SuggestionRow.refused))
        await session.execute(update(SuggestionRow).where(suggested).values(words=""))
        await session.execute(update(KeptRow).where(KeptRow.job_id == job.id).values(evidence=""))
        await _forget_last_change(session, job)
        await session.execute(
            update(TriggerDeliveryRow)
            .where(TriggerDeliveryRow.job_id == job.id)
            .values(payload={}, news=None, reported_at=self._clock.now())
        )
        await self._budget.keep_open_calls(session, job.id)
        await session.delete(job)
        await self._events.append(session, None, "job.deleted", {"job_id": job.id}, actor)

    async def _forget_loose_files(self) -> None:
        """What a draft left behind: the page takes its files back, unless it was cut off.

        A new job holds the files it names, so those are passed over. One that let go of them just
        now has them already, which only a second statement sees.
        """
        handed_over = AskAnswerRow.materials.contains(
            func.jsonb_build_array(func.jsonb_build_object("file_id", FileRow.id))
        )
        used = or_(exists().where(JobFileRow.file_id == FileRow.id), exists().where(handed_over))
        cutoff = self._clock.now() - _LOOSE_FILES_KEPT
        old = select(FileRow.id).where(FileRow.uploaded_at < cutoff, ~used).limit(_MOST_FILES)
        async with self._database.session() as session:
            found = list(await session.scalars(old.with_for_update(skip_locked=True)))
            await session.execute(delete(FileRow).where(FileRow.id.in_(found), ~used))


def _in_use(job: JobRow, at: datetime) -> bool:
    """Whether a worker is in the middle of something that deleting would cut off unsettled."""
    return held_by_worker(job, at) and not is_final(job)


async def _forget_last_change(session: AsyncSession, job: JobRow) -> None:
    """What the standing work says of its last run, when this was it."""
    run, later = TriggerDeliveryRow, aliased(TriggerDeliveryRow)
    newer = exists().where(
        later.standing_id == run.standing_id,
        later.job_id.is_not(None),
        later.reported_at > run.reported_at,
    )
    of_job = select(run.standing_id).where(
        run.job_id == job.id, run.reported_at.is_not(None), ~newer
    )
    await session.execute(
        update(StandingWorkRow).where(StandingWorkRow.id.in_(of_job)).values(last_change="")
    )


async def _require_settled_actions(session: AsyncSession, job_id: str) -> None:
    query = select(ActionRow.status, ActionRow.title).where(
        ActionRow.job_id == job_id, ActionRow.status.in_(_UNFINISHED)
    )
    for status, title in await session.execute(query):
        if status == ActionStatus.EXECUTING:
            raise Conflict(f'"{title}" is being carried out right now. Try again in a moment.')
        raise Conflict(
            f'Nobody knows yet whether "{title}" happened, and this job holds the only record of '
            "it. Say whether it did, then delete the job."
        )
