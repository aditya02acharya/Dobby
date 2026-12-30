"""An MCP server under a test's control, on a real socket."""

import socket
import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field

import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


@dataclass
class McpSite:
    """Its tools may be added, changed and removed while it runs."""

    port: int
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
    with socket.create_server(("127.0.0.1", 0)) as listener:
        site = McpSite(listener.getsockname()[1])
        app = site.guard(site.server.streamable_http_app())
        server = uvicorn.Server(
            uvicorn.Config(app, log_config=None, lifespan="on", timeout_graceful_shutdown=1)
        )
        thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.01)
        try:
            yield site
        finally:
            server.should_exit = True
            thread.join(timeout=5)
