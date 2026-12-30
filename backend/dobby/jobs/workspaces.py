"""Clearing the sandbox workspaces of deleted jobs.

The API deletes jobs and cannot reach the sandbox, so the worker does this. The sandbox removes
unused workspaces by itself after three days; deleted material should not stay that long.
"""

from datetime import timedelta
from typing import Protocol

from sqlalchemy import select

from dobby.core.clock import Clock
from dobby.store.session import Database
from dobby.store.tables import EventRow

_LET_GO = timedelta(minutes=1)  # by then no worker still puts files into the workspace
_REMOVED_ANYWAY = timedelta(hours=72)


class JobSandbox(Protocol):
    """`Sandbox`, as far as clearing needs it."""

    async def clear(self, job_id: str) -> None: ...


class Workspaces:
    def __init__(self, database: Database, clock: Clock, sandbox: JobSandbox) -> None:
        self._database = database
        self._clock = clock
        self._sandbox = sandbox
        self._cleared: set[str] = set()  # clearing one again after a restart does no harm

    async def clear_deleted(self) -> int:
        """Housekeeping. When the sandbox does not answer, the rest waits for the next time."""
        now = self._clock.now()
        query = select(EventRow.data["job_id"].astext).where(
            EventRow.job_id.is_(None),
            EventRow.type == "job.deleted",
            EventRow.at > now - _REMOVED_ANYWAY,
            EventRow.at <= now - _LET_GO,
        )
        async with self._database.session() as session:
            deleted = set(await session.scalars(query))
        self._cleared &= deleted
        waiting = deleted - self._cleared
        for job_id in waiting:
            await self._sandbox.clear(job_id)
            self._cleared.add(job_id)
        return len(waiting)
