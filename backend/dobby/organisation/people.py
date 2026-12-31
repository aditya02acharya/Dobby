"""The people who use this installation and their roles."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Protocol

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Person, PersonWrite, Role
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, KeptRow, PersonRow, SessionRow

from .passcodes import hash_passcode

_RESERVED = frozenset({"agent", "engine"})  # authors of versions and events that nobody made
_FIRST_OWNER = "Owner"
_LOCK = 0x0D0BB2


class Leaving(Protocol):
    """Deals with the work of somebody who is being removed or may only read from now on, in the
    transaction that does it."""

    async def settle(
        self, session: AsyncSession, leaving: PersonRow, successor: PersonRow | None, by: Person
    ) -> None: ...

    async def withdraw(self, session: AsyncSession, person: PersonRow, by: Person) -> None: ...


class People:
    """Keeps two promises: there is always an owner, and passcodes never lock every owner out."""

    def __init__(
        self, database: Database, events: EventLog, clock: Clock, leaving: Leaving
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._leaving = leaving

    async def ensure_owner(self) -> None:
        """Create the person that a fresh installation acts as."""
        async with self._one_at_a_time() as session:
            if await session.scalar(select(func.count()).select_from(PersonRow)) == 0:
                now = self._clock.now()
                session.add(PersonRow(name=_FIRST_OWNER, role=Role.OWNER, created_at=now))

    async def everyone(self) -> list[Person]:
        async with self._database.session() as session:
            rows = await session.scalars(select(PersonRow).order_by(PersonRow.created_at))
            return [Person.model_validate(row) for row in rows]

    async def add(self, write: PersonWrite, by: Person) -> Person:
        passcode_hash = await hash_passcode(write.passcode) if write.passcode else None
        async with self._one_at_a_time() as session:
            row = PersonRow(
                name=await _usable_name(session, write.name),
                role=write.role,
                passcode_hash=passcode_hash,
                created_at=self._clock.now(),
            )
            session.add(row)
            await self._finish(session, by)
            return Person.model_validate(row)

    async def change(self, person_id: str, write: PersonWrite, by: Person) -> Person:
        """Without a passcode the old one stays. A new one ends that person's sessions.

        Somebody who becomes a viewer may no longer have work done, so what they had under way
        stops.
        """
        passcode_hash = await hash_passcode(write.passcode) if write.passcode else None
        async with self._one_at_a_time() as session:
            row = await _find(session, person_id)
            await _rename(session, row, await _usable_name(session, write.name, person_id))
            if write.role == Role.VIEWER != row.role:
                await self._leaving.withdraw(session, row, by)
            row.role = write.role
            if passcode_hash is not None:
                row.passcode_hash = passcode_hash
                row.failed_sign_ins, row.locked_until = 0, None
                await session.execute(delete(SessionRow).where(SessionRow.person_id == person_id))
            await self._finish(session, by)
            return Person.model_validate(row)

    async def remove(self, person_id: str, by: Person, successor_id: str | None = None) -> None:
        """Remove a person. Their unfinished jobs are stopped and their standing work is paused,
        or both go to `successor_id`, who then answers for them."""
        if successor_id == person_id:
            raise Invalid("Nobody can take over their own work. Choose another person.")
        async with self._one_at_a_time() as session:
            row = await _find(session, person_id)
            successor = await _find(session, successor_id) if successor_id else None
            if successor is not None and successor.role == Role.VIEWER:
                raise Invalid(
                    f"{successor.name} can only read jobs, and so cannot take any over. "
                    "Choose somebody else, or give them another role first."
                )
            await self._leaving.settle(session, row, successor, by)
            await session.delete(row)
            # Without this, removing the last passcode would open everything to anyone.
            await self._finish(session, by, passcodes_in_use=row.has_passcode)

    @asynccontextmanager
    async def _one_at_a_time(self) -> AsyncGenerator[AsyncSession]:
        """The promises concern all rows together, so two changes must not interleave."""
        async with self._database.session() as session:
            await session.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": _LOCK})
            yield session

    async def _finish(
        self, session: AsyncSession, by: Person, *, passcodes_in_use: bool = False
    ) -> None:
        await session.flush()
        everyone = list(await session.scalars(select(PersonRow)))
        owners = [person for person in everyone if person.role == Role.OWNER]
        if not owners:
            raise Conflict("Someone has to be the owner. Make another person an owner first.")
        passcodes_in_use = passcodes_in_use or any(p.has_passcode for p in everyone)
        if passcodes_in_use and not any(owner.has_passcode for owner in owners):
            raise Conflict(
                "Once anyone has a passcode, everyone signs in with one, and no owner could. "
                "Give an owner a passcode first."
            )
        await self._events.append(session, None, "settings.changed", {"part": "people"}, by.name)


async def _find(session: AsyncSession, person_id: str) -> PersonRow:
    row = await session.get(PersonRow, person_id)
    if row is None:
        raise NotFound("That person is no longer here. Reload the list of people.")
    return row


async def _rename(session: AsyncSession, person: PersonRow, name: str) -> None:
    """What is still theirs goes by the new name, or they would count as a stranger to it. What
    happened stays recorded under the name of that day."""
    if name == person.name:
        return
    person.name = name
    for table, whose, named in (
        (JobRow, JobRow.requested_by_id, JobRow.requested_by),
        (KeptRow, KeptRow.person_id, KeptRow.by),
    ):
        await session.execute(update(table).where(whose == person.id).values({named: name}))


async def _usable_name(session: AsyncSession, name: str, except_id: str = "") -> str:
    name = name.strip()
    if not name:
        raise Invalid("A person needs a name.")
    if name.casefold() in _RESERVED:
        raise Invalid(f"Records use the name “{name}” for Dobby itself. Choose another name.")
    taken = await session.scalar(
        select(PersonRow.id).where(
            func.lower(PersonRow.name) == func.lower(name), PersonRow.id != except_id
        )
    )
    if taken:
        raise Conflict(f"There is already someone called {name}. Choose another name.")
    return name
