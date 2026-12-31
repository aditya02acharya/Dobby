"""A gateway that answers with more than anybody asked for."""

import gzip
import tracemalloc
from collections.abc import AsyncIterator, Generator
from typing import Any

import httpx2
import pytest
from starlette.responses import Response, StreamingResponse

from dobby.contract import GatewayWrite
from dobby.gateway import transport
from dobby.gateway.failures import RequestFailed
from dobby.gateway.transport import Connection, Outgoing, Transport
from dobby.services import Services
from tests.support.web import Site, running_site

_MEGABYTE = 1024 * 1024
_UNPACKED = 300 * _MEGABYTE


@pytest.fixture(scope="module")
def bomb() -> bytes:
    return gzip.compress(b" " * _UNPACKED)


@pytest.fixture
def site() -> Generator[Site]:
    with running_site() as site:
        yield site


@pytest.fixture
async def connection(services: Services, site: Site) -> Connection:
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Large", preset="custom", base_url=f"{site.url}/v1")
    async with services.database.session() as session:
        gateway_id = await services.gateways.insert(session, write, owner.name)
    return await services.gateways.connection(gateway_id)


async def read(connection: Connection, url: str) -> list[Any]:
    carrier = Transport(httpx2.AsyncHTTPTransport())
    try:
        asked = Outgoing(wire="chat", url=url, body={"model": "m"})
        async with carrier.post(connection, asked) as reply:
            return [chunk async for chunk in reply.chunks]
    finally:
        await carrier.close()


@pytest.mark.parametrize("kind", ["application/json", "text/event-stream"])
async def test_a_compressed_answer_is_not_unpacked(
    site: Site, connection: Connection, bomb: bytes, kind: str
) -> None:
    site.pages["/v1/x"] = Response(bomb, media_type=kind, headers={"content-encoding": "gzip"})
    carrier = Transport(httpx2.AsyncHTTPTransport())
    tracemalloc.start()
    try:
        with pytest.raises(RequestFailed, match="compressed"):
            await carrier.get(connection, f"{site.url}/v1/x")
        with pytest.raises(RequestFailed, match="compressed"):
            await read(connection, f"{site.url}/v1/x")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
        await carrier.close()
    assert peak < 50 * _MEGABYTE
    assert {each.headers["accept-encoding"] for each in site.requests} == {"identity"}


async def test_an_answer_ends_at_the_limit_for_its_kind(
    site: Site, connection: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transport, "_LARGEST_ANSWER", 10_000)
    monkeypatch.setattr(transport, "_LARGEST_STREAM", 30_000)

    def page(count: int, kind: str) -> Response:
        async def pieces() -> AsyncIterator[bytes]:
            for _ in range(count):
                yield b'data: {"a": 1}\n\n' + b": more\n\n" * 100

        return StreamingResponse(pieces(), media_type=kind)

    site.pages["/v1/x"] = page(20, "text/event-stream")
    assert len(await read(connection, f"{site.url}/v1/x")) == 20
    for count, kind in ((20, "application/json"), (60, "text/event-stream")):
        site.pages["/v1/x"] = page(count, kind)
        with pytest.raises(RequestFailed, match="too large") as failed:
            await read(connection, f"{site.url}/v1/x")
        assert failed.value.started


async def test_a_token_server_is_held_to_it_too(
    services: Services, site: Site, bomb: bytes
) -> None:
    site.pages["/token"] = Response(bomb, headers={"content-encoding": "gzip"})
    with pytest.raises(httpx2.RemoteProtocolError, match="compressed"):
        await services.tokens.http.get(f"{site.url}/token")
