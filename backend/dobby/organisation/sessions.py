"""Signing in.

An installation without passcodes belongs to whoever can reach it, and everything is done as its
owner. As soon as one person has a passcode, everyone needs to sign in.
"""

import secrets
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Person, Role, Session, SignIn
from dobby.core.canonical import sha256
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, SignInRequired, TooManyAttempts
from dobby.store.session import Database
from dobby.store.tables import PersonRow, SessionRow

from .passcodes import passcode_matches

SESSION_LIFETIME = timedelta(days=30)
_FREE_ATTEMPTS = 5
_FIRST_LOCK = timedelta(seconds=30)
_LONGEST_LOCK = timedelta(minutes=15)


class Sessions:
    def __init__(self, database: Database, clock: Clock) -> None:
        self._database = database
        self._clock = clock

    async def resolve(self, token: str | None) -> Session:
        """Who a request comes from."""
        async with self._database.session() as session:
            if not await _passcodes_in_use(session):
                owner = await session.scalar(
                    select(PersonRow)
                    .where(PersonRow.role == Role.OWNER)
                    .order_by(PersonRow.created_at)
                    .limit(1)
                )
                return Session(person=_person(owner), needs_sign_in=False)
            person = None
            if token:
                person = await session.scalar(
                    select(PersonRow)
                    .join(SessionRow, SessionRow.person_id == PersonRow.id)
                    .where(
                        SessionRow.token_hash == _token_hash(token),
                        SessionRow.expires_at > self._clock.now(),
                    )
                )
            return Session(person=_person(person), needs_sign_in=person is None)

    async def sign_in(self, attempt: SignIn) -> tuple[Person, str]:
        """Check the passcode and return the person with a new session token."""
        row = await self._admit(attempt.name.strip())
        stored = row.passcode_hash if row else None
        if not await passcode_matches(attempt.passcode, stored) or row is None:
            raise SignInRequired("That name and passcode do not match. Check both and try again.")
        return Person.model_validate(row), await self.start(row.id, proven=stored)

    async def start(self, person_id: str, *, proven: str | None = None) -> str:
        """Open a session and return its token, which is stored only as a hash.

        `proven` is the passcode hash that was checked. If it has been replaced since, the new
        passcode has ended this person's sessions and the old one must not open another.
        """
        token = secrets.token_urlsafe(32)
        now = self._clock.now()
        async with self._database.session() as session:
            person = await session.get(PersonRow, person_id, with_for_update=True)
            if person is None or (proven is not None and person.passcode_hash != proven):
                raise Conflict("Your sign-in details changed just now. Sign in again.")
            person.failed_sign_ins, person.locked_until = 0, None
            await session.execute(delete(SessionRow).where(SessionRow.expires_at <= now))
            session.add(
                SessionRow(
                    token_hash=_token_hash(token),
                    person_id=person_id,
                    created_at=now,
                    expires_at=now + SESSION_LIFETIME,
                )
            )
        return token

    async def end(self, token: str) -> None:
        async with self._database.session() as session:
            await session.execute(
                delete(SessionRow).where(SessionRow.token_hash == _token_hash(token))
            )

    async def _admit(self, name: str) -> PersonRow | None:
        """The person to check a passcode for, unless there were too many wrong ones.

        The attempt counts as wrong before it is checked, and `start` clears the count when it was
        right. Counting afterwards would let any number of guesses made at once be checked.
        """
        now = self._clock.now()
        async with self._database.session() as session:
            row = await session.scalar(
                select(PersonRow)
                .where(func.lower(PersonRow.name) == func.lower(name))
                .with_for_update()
            )
            if row is None:
                return None
            if row.locked_until and row.locked_until > now:
                seconds = max(1, round((row.locked_until - now).total_seconds()))
                raise TooManyAttempts(
                    f"Too many wrong passcodes. Try again in {seconds} seconds.",
                    retry_after_seconds=seconds,
                )
            row.failed_sign_ins += 1
            excess = row.failed_sign_ins - _FREE_ATTEMPTS
            if excess >= 0:
                row.locked_until = now + min(_FIRST_LOCK * 2 ** min(excess, 10), _LONGEST_LOCK)
            return row


async def _passcodes_in_use(session: AsyncSession) -> bool:
    query = select(PersonRow.id).where(PersonRow.passcode_hash.is_not(None)).limit(1)
    return await session.scalar(query) is not None


def _person(row: PersonRow | None) -> Person | None:
    return None if row is None else Person.model_validate(row)


def _token_hash(token: str) -> str:
    return sha256(token.encode())
