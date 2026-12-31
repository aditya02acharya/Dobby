"""An MCP server under a test's control, on a real socket."""

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field

from mcp.server.mcpserver import MCPServer
from mock_gateway.testing import running
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from .web import port_of


@dataclass
class McpSite:
    """Its tools may be added, changed and removed while it runs."""

    port: int = 0  # known once it runs
    server: MCPServer = field(default_factory=lambda: MCPServer("Tracker"))
    token: str = ""  # when set, requests without it are refused
    broken: int = 0  # when set, every request is answered with this status
    requests: list[Request] = field(default_factory=list)
    closed: list[int] = field(default_factory=list)  # what its tool for closing issues has done

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/mcp"

    def guard(self, app: ASGIApp) -> ASGIApp:
        async def guarded(scope: Scope, receive: Receive, send: Send) -> None:
            if scope["type"] != "http":
                await app(scope, receive, send)
                return
            request = Request(scope)
            self.requests.append(request)
            if self.token and request.headers.get("authorization") != f"Bearer {self.token}":
                await Response("sign in", 401)(scope, receive, send)
            elif self.broken:
                await Response("broken", self.broken)(scope, receive, send)
            else:
                await app(scope, receive, send)

        return guarded


@contextmanager
def running_mcp_server() -> Generator[McpSite]:
    site = McpSite()
    with running(site.guard(site.server.streamable_http_app()), lifespan="on") as url:
        site.port = port_of(url)
        yield site
