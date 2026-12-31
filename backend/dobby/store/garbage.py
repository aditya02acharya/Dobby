"""Removes file contents that no row refers to any more.

Deleting a job deletes its rows at once. The files behind them are shared by hash, so they can
only go when nothing else uses them, and only when these are the files of this database.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ARRAY, Select, Text, cast, delete, func, select, union
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.core.clock import Clock

from .blobs import Blobs
from .pairing import Pairing
from .session import Database
from .tables import Base, FileRow, LookRow, ToolCallRow

log = logging.getLogger(__name__)

_GRACE = timedelta(hours=24)  # contents are stored before the row that refers to them


class GarbageCollector:
    def __init__(self, database: Database, blobs: Blobs, clock: Clock, pairing: Pairing) -> None:
        self._database = database
        self._pairing = pairing
        self._blobs = blobs
        self._clock = clock

    async def run(self) -> int:
        """Delete unused contents older than a day, and return how many there were."""
        cutoff = self._clock.now() - _GRACE
        # List first, then ask what is used: anything stored from now on is not on the list.
        candidates = await self._stored_before(cutoff)
        async with self._database.session() as session:
            if problem := await self._pairing.problem(session):
                log.warning("Nothing is cleaned up. %s", problem)
                return 0
            # A look is shared by every file of the same content, and goes with the last of them.
            await session.execute(
                delete(LookRow).where(LookRow.file_sha256.not_in(select(FileRow.sha256)))
            )
            unused = candidates - await _used(session)
        await asyncio.to_thread(self._delete, unused, cutoff)
        await asyncio.to_thread(self._blobs.delete_drafts_before, cutoff)
        return len(unused)

    async def unused(self) -> tuple[int, int]:
        """How many contents no row refers to, and how many there are."""
        stored = await self._stored_before(self._clock.now())
        async with self._database.session() as session:
            return len(stored - await _used(session)), len(stored)

    async def _stored_before(self, moment: datetime) -> set[str]:
        return await asyncio.to_thread(lambda: set(self._blobs.stored_before(moment)))

    def _delete(self, names: set[str], cutoff: datetime) -> None:
        for name in names:
            self._blobs.delete_if_stored_before(name, cutoff)


async def _used(session: AsyncSession) -> set[str]:
    found = await session.execute(union(*_references()))
    return {str(name) for name in found.scalars()}


def _references() -> list[Select[Any]]:
    """One query for each column marked as a blob reference in the tables, and those for
    pictures that an agent looked at, which stand in the data of the call that brought them."""
    shown = (
        func.jsonb_path_query(ToolCallRow.data, cast(path, JSONPATH), type_=JSONB)
        for path in ("$.pictures[*].sha256", "$.looked.sha256")
    )
    return [
        *(select(each.op("#>>", return_type=Text)(cast([], ARRAY(Text)))) for each in shown),
        *(
            select(func.unnest(column) if isinstance(column.type, ARRAY) else column)
            for table in Base.metadata.sorted_tables
            for column in table.columns
            if column.info.get("blob")
        ),
    ]
