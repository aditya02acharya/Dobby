"""What an answer over HTTP says, or does not say, about whether a call was carried out."""

import asyncio
import gzip
import socket
from collections.abc import AsyncIterator

import pytest
import uvicorn
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from dobby.connections.client import McpClient, Server
from dobby.connections.problems import CallRefused, NoAnswer, Unreachable
from dobby.connections.results import result_text
from tests.support.old_mcp import Broken, OldServer, paid, serve
from tests.support.web import Site, running_site


@pytest.fixture
def site():
    with running_site() as site:
        yield site


async def pay(site: Site, server: OldServer) -> str:
    client = McpClient(list_seconds=5, call_seconds=2)
    async with (
        asyncio.timeout(20),
        client.session(Server("Old", serve(site, server), None)) as session,
    ):
        await session.tools()
        result = await session.call("pay", {}, "act_1")
    return result_text(result)


async def test_an_older_server(site):
    server = OldServer(paid)
    assert await pay(site, server) == "Paid"
    assert server.calls == 1


async def test_a_refused_stream_says_nothing_about_a_call_that_breaks(site):
    """The answer 405 is for the stream of news, and arrives while the call is under way."""
    called = asyncio.Event()

    async def late(_: Request) -> Response:
        while not called.is_set():
            await asyncio.sleep(0.01)
        return Response(status_code=405)

    async def breaks(_: Request) -> Response:
        return Broken(before_breaking=called)

    server = OldServer(breaks, stream=late)
    with pytest.raises(NoAnswer):
        await pay(site, server)
    assert server.calls == 1


@pytest.mark.parametrize(
    "strange",
    [
        Response(status_code=202),
        Response("<p>Thank you</p>", media_type="text/html"),
        Response(status_code=303, headers={"location": "/thanks"}),
        Response("oops", status_code=500),
        Broken(),
    ],
)
async def test_an_answer_that_is_none_leaves_the_call_open(site, strange):
    async def answer(_: Request) -> Response:
        return strange

    server = OldServer(answer)
    with pytest.raises(NoAnswer):
        await pay(site, server)
    assert server.calls == 1


async def test_a_small_answer_that_unpacks_to_a_huge_one_is_not_taken(site):
    async def bomb(_: Request) -> Response:
        packed = gzip.compress(b" " * 50_000_000)
        return Response(packed, media_type="application/json", headers={"content-encoding": "gzip"})

    server = OldServer(bomb)
    with pytest.raises(NoAnswer, match=r"^Old compresses .* turn compression off .* carried out"):
        await pay(site, server)
    assert {each.headers["accept-encoding"] for each in site.requests} == {"identity"}
    site.pages["/mcp"] = Response(
        gzip.compress(b" " * 50_000_000),
        media_type="application/json",
        headers={"content-encoding": "gzip"},
    )
    with pytest.raises(Unreachable, match=r"^Old compresses .* turn compression off"):
        async with McpClient().session(Server("Old", f"{site.url}/mcp", None)) as session:
            await session.tools()


async def test_a_refusal_that_came_compressed_says_so(site):
    async def refuses(_: Request) -> Response:
        packed = gzip.compress(b'{"error": "No such account"}')
        return Response(packed, status_code=422, headers={"content-encoding": "gzip"})

    with pytest.raises(CallRefused, match=r"^Old refused the request: .* turn compression off"):
        await pay(site, OldServer(refuses))


async def test_a_server_that_dies_during_the_call():
    """The library tries to read on and cannot connect. The call itself had arrived."""
    listener = socket.create_server(("127.0.0.1", 0))

    async def dies(_: Request) -> Response:
        async def events() -> AsyncIterator[bytes]:
            yield b"id: 1\nretry: 10\ndata: \n\n"
            for each in web.servers:
                each.close()

        return StreamingResponse(events(), media_type="text/event-stream")

    server = OldServer(dies)
    web = uvicorn.Server(uvicorn.Config(server, log_config=None, lifespan="off"))
    running = asyncio.create_task(web.serve([listener]))
    try:
        client = McpClient(list_seconds=5, call_seconds=5)
        address = f"http://127.0.0.1:{listener.getsockname()[1]}/mcp"
        with pytest.raises(NoAnswer):
            async with client.session(Server("Old", address, None)) as session:
                await session.call("pay", {}, "act_1")
    finally:
        web.should_exit = True
        await running
    assert server.calls == 1


async def test_a_refusal_in_the_protocol_is_a_certain_failure(site):
    async def refuses(request: Request) -> Response:
        error = {"code": -32602, "message": "The amount is missing\x00"}
        return JSONResponse({"jsonrpc": "2.0", "id": request.state.message["id"], "error": error})

    with pytest.raises(CallRefused, match="The amount is missing"):
        await pay(site, OldServer(refuses))


@pytest.mark.parametrize("how", ["slow", "breaks", "refuses"])
async def test_what_goes_wrong_while_leaving_does_not_undo_an_answer(site, how):
    async def goodbye(_: Request) -> Response:
        if how == "slow":
            await asyncio.sleep(10)
        return Broken() if how == "breaks" else Response(status_code=500)

    loop = asyncio.get_running_loop()
    before = loop.time()
    address = serve(site, OldServer(paid, goodbye=goodbye))
    client = McpClient(list_seconds=5, call_seconds=60)
    async with client.session(Server("Old", address, None)) as session:
        result = await session.call("pay", {}, "act_1")
    assert result_text(result) == "Paid"
    assert loop.time() - before < 6
