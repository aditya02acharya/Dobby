"""Whether the stored files belong to this database.

Contents that no row refers to are deleted. Beside another database, or a new one, that would be
every file there is. So the database and the files carry the same identity: a dump takes one along
and a copy of the files the other, and nothing is deleted while the two are not equal.
"""

import asyncio

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import Insert, insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.core.clock import Clock
from dobby.core.ids import new_id

from .blobs import Blobs
from .session import Database
from .tables import InstallationRow

_WHAT_TO_DO = (
    "So no stored file is deleted, not even those of deleted jobs. Restore the database that they "
    "belong to, or accept them as they are: see “When files and database do not belong together” "
    "in docs/OPERATIONS.md."
)


class Pairing:
    def __init__(self, database: Database, blobs: Blobs, clock: Clock) -> None:
        self._database = database
        self._blobs = blobs
        self._clock = clock

    async def prepare(self) -> None:
        """Make a pair of a database and a store without files. Files that are there already may be
        somebody's only copy, and wait for a restore or a person."""
        if not await asyncio.to_thread(self._blobs.is_empty):
            return
        async with self._database.session() as session:
            await session.execute(self._new_row().on_conflict_do_nothing())
            identity = (await session.scalars(select(InstallationRow.identity))).one()
        await asyncio.to_thread(self._blobs.identify, identity)

    async def problem(self, session: AsyncSession) -> str:
        """Why nothing may be deleted, and what to do. Empty when the two belong together."""
        database = await session.scalar(select(InstallationRow.identity))
        files = await asyncio.to_thread(self._blobs.identity)
        if database and database == files:
            return ""
        if not files:
            what = "The stored files do not say which database they belong to."
        elif not database:
            what = "This database is new, and the stored files belong to another one."
        else:
            what = "The stored files belong to another database than this one."
        return f"{what} {_WHAT_TO_DO}"

    async def accept(self) -> None:
        """A person says that they belong together from now on.

        The identity is a new one, so that a later restore of only one of the two is noticed.
        """
        new = self._new_row()
        replaced = new.on_conflict_do_update(
            index_elements=[InstallationRow.id],
            set_={"identity": new.excluded.identity, "created_at": new.excluded.created_at},
        ).returning(InstallationRow.identity)
        async with self._database.session() as session:
            identity = (await session.scalars(replaced)).one()
        await asyncio.to_thread(self._blobs.identify, identity)

    def _new_row(self) -> Insert:
        values = {"id": 1, "identity": new_id("ins"), "created_at": self._clock.now()}
        return insert(InstallationRow).values(values)
