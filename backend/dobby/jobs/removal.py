"""Deleting a job, by a person or because it was kept long enough.

Rows that belong to a job go with it. File contents follow within a day (`store.garbage`) and the
job's workspace within minutes (`jobs.workspaces`). What a job cost stays in the total of its day.
"""

import logging
from datetime import timedelta

from sqlalchemy import delete, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.budget.ledger import Budget
from dobby.contract import FINAL_STATUSES, ActionStatus, MemoryStatus, Person
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.organisation.access import Authority, require_job
from dobby.organisation.preferences import Preferences
from dobby.sources.files import Files
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import (
    ActionRow,
    FileRow,
    JobFileRow,
    JobRow,
    MemoryRow,
    TriggerDeliveryRow,
)

from .state import held_by_worker

log = logging.getLogger(__name__)

_UNFINISHED = (ActionStatus.EXECUTING, ActionStatus.UNKNOWN)
_LOOSE_FILES_KEPT = timedelta(days=7)  # uploaded, and then no job was started with them
_BATCH = 100


class Removal:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        files: Files,
        budget: Budget,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._files = files
        self._budget = budget

    async def delete(self, job_id: str, person: Person) -> None:
        """Delete a job with everything it holds. One that runs is stopped by this.

        A worker in the middle of a step finds the job gone and drops the step. The call it was
        making still counts towards the day.
        """
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE)
            held = held_by_worker(job, self._clock.now())
        if not held:
            await self._budget.recover(job_id)
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            await _require_settled_actions(session, job_id)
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
        unfinished = exists().where(
            ActionRow.job_id == JobRow.id, ActionRow.status.in_(_UNFINISHED)
        )
        old = (
            select(JobRow)
            .where(
                JobRow.status.in_(FINAL_STATUSES),
                JobRow.finished_at < now - timedelta(days=days),
                ~unfinished,
            )
            .limit(_BATCH)
            .with_for_update(skip_locked=True)
        )
        async with self._database.session() as session:
            jobs = list(await session.scalars(old))
            for job in jobs:
                await self._remove(session, job, "retention")
        if jobs:
            log.info("Deleted jobs past their retention period", extra={"jobs": len(jobs)})
        return len(jobs)

    async def _remove(self, session: AsyncSession, job: JobRow, actor: str) -> None:
        await self._files.release(session, job.id)
        lessons = MemoryRow.job_id == job.id
        # A lesson nobody accepted is only a guess about this job. An accepted one is kept, but
        # what happened here, which it quotes, is not.
        await session.execute(
            delete(MemoryRow).where(lessons, MemoryRow.status == MemoryStatus.CANDIDATE)
        )
        await session.execute(update(MemoryRow).where(lessons).values(evidence=""))
        await session.execute(
            update(TriggerDeliveryRow)
            .where(TriggerDeliveryRow.job_id == job.id)
            .values(payload={}, reported_at=self._clock.now())
        )
        await session.delete(job)
        await self._events.append(session, None, "job.deleted", {"job_id": job.id}, actor)

    async def _forget_loose_files(self) -> None:
        used = exists().where(JobFileRow.file_id == FileRow.id)
        cutoff = self._clock.now() - _LOOSE_FILES_KEPT
        async with self._database.session() as session:
            await session.execute(delete(FileRow).where(FileRow.uploaded_at < cutoff, ~used))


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
