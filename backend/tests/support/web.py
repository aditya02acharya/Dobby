"""A website under a test's control, on a real socket."""

from collections.abc import AsyncIterator, Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field

from mock_gateway.testing import running
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]

type Answer = Response | Callable[[Request], Response]


@dataclass
class Site:
    """`pages` maps a path to its answer and may be changed while the site runs."""

    port: int = 0  # known once it runs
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


def port_of(url: str) -> int:
    return int(url.rpartition(":")[2])


@contextmanager
def running_site() -> Generator[Site]:
    site = Site()

    async def answer(request: Request) -> Response:
        site.requests.append(request)
        page = site.pages.get(request.url.path, Response("Nothing here", 404))
        return page(request) if callable(page) and not isinstance(page, Response) else page

    app = Starlette(routes=[Route("/{path:path}", answer, methods=METHODS)])
    with running(app) as url:
        site.port = port_of(url)
        yield site


def in_pieces(
    pieces: Callable[[], AsyncIterator[bytes]], headers: Mapping[str, str]
) -> Callable[[Request], Response]:
    """An answer whose length is not announced."""
    return lambda _: StreamingResponse(pieces(), headers=dict(headers))
