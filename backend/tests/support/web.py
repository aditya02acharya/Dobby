"""A website under a test's control, on a real socket."""

import socket
import threading
import time
from collections.abc import AsyncIterator, Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]

type Answer = Response | Callable[[Request], Response]


@dataclass
class Site:
    """`pages` maps a path to its answer and may be changed while the site runs."""

    port: int
    pages: dict[str, Answer] = field(default_factory=dict)
    requests: list[Request] = field(default_factory=list)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def html(self, path: str, body: str, **headers: str) -> None:
        self.pages[path] = Response(body, media_type="text/html", headers=headers)

    def paths(self) -> list[str]:
        """What was asked for, leaving out robots.txt."""
        return [r.url.path for r in self.requests if r.url.path != "/robots.txt"]


@contextmanager
def running_site() -> Generator[Site]:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        site = Site(listener.getsockname()[1])

        async def answer(request: Request) -> Response:
            site.requests.append(request)
            page = site.pages.get(request.url.path, Response("Nothing here", 404))
            return page(request) if callable(page) and not isinstance(page, Response) else page

        app = Starlette(routes=[Route("/{path:path}", answer, methods=METHODS)])
        server = uvicorn.Server(
            uvicorn.Config(app, log_config=None, lifespan="off", timeout_graceful_shutdown=1)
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


def in_pieces(
    pieces: Callable[[], AsyncIterator[bytes]], headers: Mapping[str, str]
) -> Callable[[Request], Response]:
    """An answer whose length is not announced."""
    return lambda _: StreamingResponse(pieces(), headers=dict(headers))
