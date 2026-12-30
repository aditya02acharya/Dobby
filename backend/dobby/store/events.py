"""The ordered, append-only event log.

Numbers are handed out while transactions run, but transactions commit in any order. A reader that
simply asked for everything after number 7 could see 9, move on, and never see 8. So each writer
announces, through a shared advisory lock it holds until its transaction ends, the last number
that was taken before it started. Everything up to the lowest announced number is settled:
committed and visible, or rolled back for good. Readers stop there. Writers never wait for each
other, which one exclusive lock would have made them do.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from sqlalchemy import BigInteger, bindparam, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import LiveEvent, TraceEvent
from dobby.core.clock import Clock

from .listener import EVENTS_CHANNEL, LIVE_CHANNEL, Listener, split_live
from .session import Database
from .tables import EventRow
from .tables.base import storable_json

log = logging.getLogger(__name__)

_PAGE = 500
_UNSETTLED_SECONDS = 0.05  # a rolled back writer sends no notification, so look again soon
_IDLE_SECONDS = 30.0  # a safety net for a connection that died without a sound
_LIVE_INTERVAL = 0.1

# Advisory keys are 64-bit: ours in the high 16 bits, an event number in the low 48.
_KEY = 0x0D0B << 48
_LAST_SEQ = "(SELECT last_value - (NOT is_called)::int FROM events_seq_seq)"

_ANNOUNCE = text(f"SELECT pg_advisory_xact_lock_shared(:key + {_LAST_SEQ})").bindparams(
    bindparam("key", _KEY, BigInteger)
)
_HIGHEST = text(f"SELECT {_LAST_SEQ}")
_LOWEST_ANNOUNCED = text(
    """
    SELECT min(((classid::bigint << 32) | objid::bigint) - :key)
    FROM pg_locks
    WHERE locktype = 'advisory' AND objsubid = 1 AND granted
      AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
      AND ((classid::bigint << 32) | objid::bigint) >> 48 = :key >> 48
    """
).bindparams(bindparam("key", _KEY, BigInteger))


@dataclass(frozen=True)
class _Page:
    events: list[TraceEvent]
    through: int  # every event up to here is in the page or does not exist
    settled: bool  # False while a transaction may still add an event before those already there


class EventLog:
    def __init__(self, database: Database, clock: Clock) -> None:
        self._database = database
        self._clock = clock
        self._listener = Listener(database.dsn)
        self._drafts: dict[tuple[str, str, str], LiveEvent] = {}
        self._senders: dict[tuple[str, str, str], asyncio.Task[None]] = {}

    async def append(
        self,
        s: AsyncSession,
        job_id: str | None,
        type: str,  # noqa: A002
        data: dict[str, Any],
        actor: str = "engine",
    ) -> int:
        """Record an event in the caller's transaction and return its number.

        Readers wait for that transaction, so do nothing slow in it (no model or network calls).

        An event without a job reaches everyone who is signed in, so its data should be ids only.
        """
        await s.execute(_ANNOUNCE)
        row = EventRow(job_id=job_id, type=type, actor=actor, at=self._clock.now(), data=data)
        s.add(row)
        await s.flush()
        await s.execute(select(func.pg_notify(EVENTS_CHANNEL, "")))  # sent when it commits
        return row.seq

    async def head(self) -> int:
        """The number up to which the log is settled: where a new reader starts."""
        async with self._database.session() as session:
            return (await self._horizon(session))[0]

    async def read(
        self, after: int = 0, *, job_id: str | None = None, limit: int = _PAGE
    ) -> list[TraceEvent]:
        """Stored events in order. The last one's number is always safe to continue from."""
        return (await self._page(after, limit, job_id)).events

    async def follow(self, after: int) -> AsyncGenerator[TraceEvent]:
        """Everything after `after`, then everything new, in order and once each."""
        async with aclosing(self.stream(after)) as stream:
            async for event in stream:
                if isinstance(event, TraceEvent):
                    yield event

    async def stream(self, after: int) -> AsyncGenerator[TraceEvent | LiveEvent]:
        """`follow`, with live events mixed in as they come."""
        now = asyncio.get_running_loop().time
        async with self._listener.subscribe() as subscription:
            read, look_again_at = True, now()
            while not self._listener.stopping:
                for live in subscription.take_live():
                    yield live
                if read:
                    page = await self._page(after, _PAGE, None)
                    for event in page.events:
                        yield event
                    after = max(after, page.through)
                    if len(page.events) == _PAGE:
                        continue
                    look_again_at = now() + (_IDLE_SECONDS if page.settled else _UNSETTLED_SECONDS)
                read = await subscription.wait_until(look_again_at)

    async def live(self, job_id: str, kind: str, data: dict[str, Any]) -> None:
        """Show something that is not worth storing, such as text while it is being written.

        `data` is a snapshot: it replaces the one before it for the same job, kind and
        `strand_id`. Snapshots that arrive faster than a person can see are skipped, never the
        last one. Losing one is harmless, so failure to send does not disturb the caller.
        """
        key = (job_id, kind, str(data.get("strand_id", "")))
        # Text that arrives in pieces can end in half a character, which no reader could decode.
        self._drafts[key] = LiveEvent(job_id=job_id, kind=kind, data=storable_json(data))
        if key not in self._senders:
            self._senders[key] = asyncio.create_task(self._send_drafts(key))

    def end_streams(self) -> None:
        """Finish every `stream` and `follow`, so that an open tab does not hold up a shutdown."""
        self._listener.stop()

    async def close(self) -> None:
        senders = list(self._senders.values())
        for sender in senders:
            sender.cancel()
        await asyncio.gather(*senders, return_exceptions=True)
        await self._listener.close()

    async def _send_drafts(self, key: tuple[str, str, str]) -> None:
        try:
            while draft := self._drafts.pop(key, None):
                async with self._database.session() as session:
                    for payload in split_live(draft):
                        await session.execute(select(func.pg_notify(LIVE_CHANNEL, payload)))
                await asyncio.sleep(_LIVE_INTERVAL)
        except SQLAlchemyError as error:
            log.warning("Could not send a live event", extra={"cause": str(error)})
        finally:
            self._drafts.pop(key, None)
            del self._senders[key]

    async def _horizon(self, session: AsyncSession) -> tuple[int, bool]:
        """The settled number, and whether that is all there is.

        The order matters. A writer that is not yet visible in the second query takes its number
        after the first, so its number is higher than the one read there. Each statement sees
        everything committed before it began, because sessions run at `READ COMMITTED`.
        """
        highest: int = (await session.execute(_HIGHEST)).scalar_one()
        announced: int | None = (await session.execute(_LOWEST_ANNOUNCED)).scalar_one()
        if announced is None or announced >= highest:
            return highest, True
        return announced, False

    async def _page(self, after: int, limit: int, job_id: str | None) -> _Page:
        async with self._database.session() as session:
            through, settled = await self._horizon(session)
            query = select(EventRow).where(EventRow.seq > after, EventRow.seq <= through)
            if job_id is not None:
                query = query.where(EventRow.job_id == job_id)
            rows = await session.scalars(query.order_by(EventRow.seq).limit(limit))
            events = [TraceEvent.model_validate(row) for row in rows]
        if len(events) == limit:
            through = events[-1].seq
        return _Page(events, through, settled)
