"""The gateway's side of a relay call: queue the request, wait, and record how it ended."""

import asyncio
import time
from collections.abc import AsyncGenerator, Callable

from ..errors import GatewayError
from ..exchange import Exchange, finish_exchange
from ..model import Model
from ..reply import Reply
from ..request import ModelRequest
from ..settings import Settings
from .models import PREFIX
from .page import full_page
from .store import STALE_AFTER, Answer, RelayStore

POLL_SECONDS = 0.2


class Relay:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.keepalive = min(settings.relay_keepalive, STALE_AFTER / 2)
        self.store = RelayStore(settings.relay_dir)

    async def ask(
        self, model: Model, request: ModelRequest, record: Callable[[Exchange], None]
    ) -> AsyncGenerator[Exchange | None]:
        """Yield None whenever the client should hear a sign of life, then the exchange.

        Raises GatewayError when nobody answers in time. If the client leaves, the request is
        withdrawn so that nobody spends effort on it.
        """
        settings = self.settings
        pending = self.store.submit(
            model.id.removeprefix(PREFIX),
            request.wire,
            request.raw,
            settings.relay_timeout,
            settings.relay_strictness,
        )
        status, answer = "cancelled", None
        exchange: Exchange | None = None
        try:
            self.store.attach_page(pending, full_page(pending))
            signalled = time.monotonic()
            yield None
            while (answer := self.store.take_answer(pending)) is None:
                if time.time() > pending.expires_at:
                    status = "expired"
                    raise GatewayError(
                        504, "Nobody answered this relay request in time.", error_type="timeout"
                    )
                if time.monotonic() - signalled >= self.keepalive:
                    signalled = time.monotonic()
                    self.store.keep_alive(pending)
                    yield None
                await asyncio.sleep(POLL_SECONDS)
            status = "answered"
            exchange = finish_exchange(model, request, _reply(answer))
            record(exchange)
        finally:
            # Logged before the client hears the answer, so its next turn can be compared.
            self.store.close(pending, status, answer, exchange)
        yield exchange


def _reply(answer: Answer) -> Reply:
    return Reply(text=answer.text, calls=answer.tool_calls, finish=answer.finish)
