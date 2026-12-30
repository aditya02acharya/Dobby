"""Send exchanges over HTTP, at the pace the reply or the relay asks for."""

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing

from fastapi.responses import JSONResponse, Response, StreamingResponse

from .errors import GatewayError
from .exchange import Exchange
from .wires import WireFormat

KEEP_ALIVE = ": MOCK GATEWAY PROCESSING\n\n"
STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def send(exchange: Exchange, wire: WireFormat) -> Response:
    if exchange.request.stream:
        return _event_stream(_paced(exchange, wire))
    await asyncio.sleep(exchange.reply.delivery.seconds)
    return JSONResponse(wire.body(exchange))


def send_when_ready(
    signals: AsyncGenerator[Exchange | None], wire: WireFormat, *, stream: bool
) -> Response:
    """Answer 200 at once and show life until the exchange arrives.

    A plain JSON response gets leading spaces, which JSON allows. A late failure is therefore an
    error inside a 200 response, as it is with real gateways that do this.
    """
    if stream:
        return _event_stream(_relayed_stream(signals, wire))
    return StreamingResponse(_relayed_body(signals, wire), media_type="application/json")


def _event_stream(events: AsyncIterator[str]) -> Response:
    return StreamingResponse(events, media_type="text/event-stream", headers=STREAM_HEADERS)


async def _paced(exchange: Exchange, wire: WireFormat) -> AsyncIterator[str]:
    events = list(wire.stream(exchange))
    pause = exchange.reply.delivery.seconds / len(events)
    for event in events:
        await asyncio.sleep(pause)
        yield event


async def _relayed_stream(
    signals: AsyncGenerator[Exchange | None], wire: WireFormat
) -> AsyncIterator[str]:
    async with aclosing(signals) as waiting:
        try:
            async for exchange in waiting:
                if exchange is None:
                    yield KEEP_ALIVE
                    continue
                for event in wire.stream(exchange):
                    yield event
        except GatewayError as error:
            yield wire.stream_error(error)


async def _relayed_body(
    signals: AsyncGenerator[Exchange | None], wire: WireFormat
) -> AsyncIterator[str]:
    async with aclosing(signals) as waiting:
        try:
            async for exchange in waiting:
                yield " " if exchange is None else json.dumps(wire.body(exchange))
        except GatewayError as error:
            yield json.dumps(error.body())
