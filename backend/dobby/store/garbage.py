"""Removes file contents that no row refers to any more.

Deleting a job deletes its rows at once. The files behind them are shared by hash, so they can
only go when nothing else uses them.
"""

import asyncio
from datetime import datetime, timedelta

from sqlalchemy import ARRAY, Select, delete, func, select, union

from dobby.core.clock import Clock

from .blobs import Blobs
from .session import Database
from .tables import Base, FileRow, LookRow

_GRACE = timedelta(hours=24)  # contents are stored before the row that refers to them


class GarbageCollector:
    def __init__(self, database: Database, blobs: Blobs, clock: Clock) -> None:
        self._database = database
        self._blobs = blobs
        self._clock = clock

    async def run(self) -> int:
        """Delete unused contents older than a day, and return how many there were."""
        cutoff = self._clock.now() - _GRACE
        # List first, then ask what is used: anything stored from now on is not on the list.
        candidates = await asyncio.to_thread(lambda: set(self._blobs.stored_before(cutoff)))
        async with self._database.session() as session:
            # A look is shared by every file of the same content, and goes with the last of them.
            await session.execute(
                delete(LookRow).where(LookRow.file_sha256.not_in(select(FileRow.sha256)))
            )
            used = set(await session.scalars(union(*_references())))
        unused = candidates - used
        await asyncio.to_thread(self._delete, unused, cutoff)
        await asyncio.to_thread(self._blobs.delete_drafts_before, cutoff)
        return len(unused)

    def _delete(self, names: set[str], cutoff: datetime) -> None:
        for name in names:
            self._blobs.delete_if_stored_before(name, cutoff)


def _references() -> list[Select[tuple[str]]]:
    """One query for each column marked as a blob reference in the tables."""
    return [
        select(func.unnest(column) if isinstance(column.type, ARRAY) else column)
        for table in Base.metadata.sorted_tables
        for column in table.columns
        if column.info.get("blob")
    ]
