"""An MCP server of the older protocol, whose every answer a test decides."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .web import Site

type Answer = Callable[[Request], Awaitable[Response]]


async def _nothing(_: Request) -> Response:
    return Response(status_code=405)


async def _done(_: Request) -> Response:
    return Response(status_code=200)


PAY: dict[str, Any] = {"name": "pay", "inputSchema": {"type": "object"}}


@dataclass
class OldServer:
    """Speaks the protocol of 2025: a session, and a stream beside it. `calls` counts what its
    tools were asked to do, which they do before they answer."""

    call: Answer
    stream: Answer = _nothing
    goodbye: Answer = _done
    tools: tuple[dict[str, Any], ...] = (PAY,)
    calls: int = 0

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        request = Request(scope, receive)
        await (await self._answer(request))(scope, receive, send)

    async def _answer(self, request: Request) -> Response:
        if request.method == "GET":
            return await self.stream(request)
        if request.method == "DELETE":
            return await self.goodbye(request)
        message = await request.json()
        match message["method"]:
            case "initialize":
                result = {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "Old", "version": "1"},
                }
                return answer_to(message, result, {"mcp-session-id": "s1"})
            case "tools/list":
                return answer_to(message, {"tools": self.tools})
            case "tools/call":
                self.calls += 1
                request.state.message = message
                return await self.call(request)
            case "server/discover":
                error = {"code": -32601, "message": "Method not found"}
                return JSONResponse({"jsonrpc": "2.0", "id": message["id"], "error": error})
        return Response(status_code=202)


def answer_to(message: Any, result: Any, headers: dict[str, str] | None = None) -> Response:
    text = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result})
    return Response(text, media_type="application/json", headers=headers)


async def paid(request: Request) -> Response:
    text = {"type": "text", "text": "Paid"}
    return answer_to(request.state.message, {"content": [text]})


class Broken(Response):
    """Announces more than it sends, so the connection breaks in the middle."""

    def __init__(self, before_breaking: asyncio.Event | None = None) -> None:
        super().__init__()
        self._before_breaking = before_breaking

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        headers = [(b"content-type", b"application/json"), (b"content-length", b"1000")]
        await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"{", "more_body": True})
        if self._before_breaking:
            self._before_breaking.set()
            await asyncio.sleep(0.5)
        raise ConnectionError


def serve(site: Site, server: OldServer) -> str:
    """Its address."""
    site.pages["/mcp"] = lambda _: server  # ty: ignore[invalid-assignment]
    return f"{site.url}/mcp"
