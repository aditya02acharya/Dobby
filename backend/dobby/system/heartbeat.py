"""The worker saying that it runs, and what it sees.

Only the worker can reach the sandbox, and it has no port. So it writes down how things look from
where it is, and the API reads that.
"""

import asyncio
import os
import socket
from datetime import timedelta
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert

from dobby import __version__
from dobby.contract import SearchProvider
from dobby.core.clock import Clock
from dobby.core.ids import new_id
from dobby.sandbox.client import SandboxStatus
from dobby.store.session import Database
from dobby.store.tables import WorkerRow

EVERY_SECONDS = 10.0
_LOOK_EVERY = 60.0  # seconds between two looks at the sandbox and the search providers
_PATIENCE = 10.0  # for each of them, well before the worker would seem gone
_FORGET_AFTER = timedelta(days=1)


class WorkerReport(BaseModel):
    """How the parts look from the worker."""

    sandbox: SandboxStatus
    search: list[SearchProvider]


class SandboxHealth(Protocol):
    async def status(self) -> SandboxStatus: ...


class SearchHealth(Protocol):
    async def health(self) -> list[SearchProvider]: ...


class Heartbeat:
    """One for each process. The worker calls `beat` every `EVERY_SECONDS`."""

    def __init__(
        self, database: Database, clock: Clock, sandbox: SandboxHealth, search: SearchHealth
    ) -> None:
        self._database = database
        self._clock = clock
        self._sandbox = sandbox
        self._search = search
        self._id = f"{socket.gethostname()}:{os.getpid()}:{new_id('wrk')}"
        self._looked_at: float | None = None

    async def beat(self) -> None:
        """Say so first and look afterwards: a slow sandbox must not make the worker seem gone."""
        now = self._clock.now()
        row = {"id": self._id, "version": __version__, "started_at": now, "seen_at": now}
        async with self._database.session() as session:
            await session.execute(
                insert(WorkerRow)
                .values(**row, report={})
                .on_conflict_do_update(index_elements=[WorkerRow.id], set_={"seen_at": now})
            )
            await session.execute(delete(WorkerRow).where(WorkerRow.seen_at < now - _FORGET_AFTER))
        moment = self._clock.monotonic()
        if self._looked_at is not None and moment - self._looked_at < _LOOK_EVERY:
            return
        self._looked_at = moment
        report = WorkerReport(sandbox=await self._see_sandbox(), search=await self._see_search())
        async with self._database.session() as session:
            await session.execute(
                update(WorkerRow)
                .where(WorkerRow.id == self._id)
                .values(report=report.model_dump(mode="json"))
            )

    async def _see_sandbox(self) -> SandboxStatus:
        try:
            async with asyncio.timeout(_PATIENCE):
                return await self._sandbox.status()
        except TimeoutError:
            detail = f"The sandbox did not answer within {_PATIENCE:.0f} seconds."
            return SandboxStatus(ok=False, detail=detail)

    async def _see_search(self) -> list[SearchProvider]:
        try:
            async with asyncio.timeout(_PATIENCE):
                return await self._search.health()
        except TimeoutError:
            return []

    async def stop(self) -> None:
        """On a proper shutdown, so that the system page does not wait to notice."""
        async with self._database.session() as session:
            await session.execute(delete(WorkerRow).where(WorkerRow.id == self._id))
