"""One listening connection for each process, shared by everyone who follows the event log."""

import asyncio
import json
import logging
import secrets
from collections import deque
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import psycopg

from dobby.contract import LiveEvent

log = logging.getLogger(__name__)

EVENTS_CHANNEL = "dobby_events"
LIVE_CHANNEL = "dobby_live"
_PIECE = 7_500  # Postgres refuses a notification of 8000 bytes or more
_MAX_PIECES = 64
_RETRY_SECONDS = (0.2, 0.5, 1, 2, 5)
_LIVE_BACKLOG = 256  # a reader that falls this far behind loses the oldest drafts


def split_live(event: LiveEvent) -> list[str]:
    """Payloads that together carry one live event, or none when it is unreasonably large.

    Each is `<id>:<index>:<count>:<piece>`. `json.dumps` writes ASCII, so a character is a byte.
    """
    body = json.dumps(event.model_dump(mode="json"), separators=(",", ":"))
    pieces = [body[at : at + _PIECE] for at in range(0, len(body), _PIECE)]
    if len(pieces) > _MAX_PIECES:
        return []
    name = secrets.token_hex(4)
    return [f"{name}:{index}:{len(pieces)}:{piece}" for index, piece in enumerate(pieces)]


class Subscription:
    """What one follower has been told since it last looked."""

    def __init__(self) -> None:
        self._wake = asyncio.Event()
        self._new_events = False
        self._live: deque[LiveEvent] = deque(maxlen=_LIVE_BACKLOG)

    def add_events(self) -> None:
        self._new_events = True
        self._wake.set()

    def add_live(self, event: LiveEvent) -> None:
        self._live.append(event)
        self._wake.set()

    def take_live(self) -> list[LiveEvent]:
        taken = list(self._live)
        self._live.clear()
        return taken

    async def wait_until(self, moment: float) -> bool:
        """Return when told something, or at `moment` on the event loop's clock.

        True means the event log should be read. Live events alone do not call for that, and do
        not put off the moment either.
        """
        try:
            async with asyncio.timeout_at(moment):
                await self._wake.wait()
        except TimeoutError:
            return True
        self._wake.clear()
        new_events, self._new_events = self._new_events, False
        return new_events or asyncio.get_running_loop().time() >= moment


class Listener:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._subscriptions: set[Subscription] = set()
        self._task: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self.stopping = False
        self._partial: dict[str, dict[int, str]] = {}

    @asynccontextmanager
    async def subscribe(self) -> AsyncGenerator[Subscription]:
        """Nothing committed after this is entered goes unannounced."""
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="event-listener")
        await self._ready.wait()
        subscription = Subscription()
        self._subscriptions.add(subscription)
        try:
            yield subscription
        finally:
            self._subscriptions.discard(subscription)

    def stop(self) -> None:
        """Ask followers to finish."""
        self.stopping = True
        self._wake_all()

    async def close(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def _run(self) -> None:
        failures = 0
        while True:
            try:
                async with await psycopg.AsyncConnection.connect(
                    self._dsn, autocommit=True, keepalives_idle=30, keepalives_interval=10
                ) as connection:
                    await connection.execute(f"LISTEN {EVENTS_CHANNEL}")
                    await connection.execute(f"LISTEN {LIVE_CHANNEL}")
                    failures = 0
                    self._ready.set()
                    self._wake_all()  # to catch up on whatever happened while disconnected
                    async for notification in connection.notifies():
                        self._receive(notification)
            except psycopg.Error as error:
                self._ready.clear()
                self._partial.clear()
                delay = _RETRY_SECONDS[min(failures, len(_RETRY_SECONDS) - 1)]
                failures += 1
                log.warning("Lost the event connection; trying again", extra={"cause": str(error)})
                await asyncio.sleep(delay)

    def _receive(self, notification: psycopg.Notify) -> None:
        if notification.channel == EVENTS_CHANNEL:
            self._wake_all()
            return
        try:
            event = self._assemble(notification.payload)
        except ValueError, KeyError:  # not ours, or from another version of Dobby
            log.warning("Ignored a live event that could not be read")
            return
        if event is not None:
            for subscription in self._subscriptions:
                subscription.add_live(event)

    def _wake_all(self) -> None:
        for subscription in self._subscriptions:
            subscription.add_events()

    def _assemble(self, payload: str) -> LiveEvent | None:
        name, index, count, piece = payload.split(":", 3)
        pieces = self._partial.setdefault(name, {})
        pieces[int(index)] = piece
        if len(pieces) < int(count):
            return None
        del self._partial[name]
        body: dict[str, Any] = json.loads("".join(pieces[at] for at in range(int(count))))
        return LiveEvent.model_validate(body)
