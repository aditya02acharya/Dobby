"""Serve the fixture web and its search.

A page is at /web/<site>/<path>. It is also at http://<site>/<path> for clients that can resolve
the fictional host names to this server, for example through Docker network aliases.
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from ..settings import Settings
from .pages import Locate, load_pages
from .search import FixtureSearch

PREFIX = "/web/"


def serve_fixture_web(app: FastAPI, settings: Settings) -> None:
    pages = load_pages()
    by_address = {(page.site, page.path): page for page in pages}
    search = FixtureSearch(pages)

    def locator(request: Request) -> Locate:
        root = str(request.base_url).rstrip("/")
        template = settings.fixture_url or root + PREFIX + "{site}/{path}"
        return lambda site, path: template.replace("{site}", site).replace("{path}", path)

    async def search_pages(
        request: Request, q: str = "", format: str = "html", pageno: int = 1
    ) -> JSONResponse:
        if format != "json":
            # SearXNG answers 403 for a format that is not enabled.
            raise HTTPException(403, "Only format=json is enabled.")
        if not q.strip():
            raise HTTPException(400, "The query is empty.")
        return JSONResponse(search.answer(q, pageno, locator(request)))

    async def read_page(request: Request, site: str, path: str) -> Response:
        page = by_address.get((site, path.rstrip("/")))
        if page is None:
            return HTMLResponse("<h1>404 Not found</h1><p>Fixture web.</p>", 404)
        return Response(page.content(locator(request)), media_type=page.media_type)

    app.add_api_route("/search", search_pages, methods=["GET"])
    app.add_api_route(PREFIX + "{site}/{path:path}", read_page, methods=["GET", "HEAD"])
    app.add_middleware(SiteHosts, sites=frozenset(page.site for page in pages))


class SiteHosts:
    """Map http://<site>/<path> onto the route for that site."""

    def __init__(self, app: ASGIApp, sites: frozenset[str]) -> None:
        self.app = app
        self.sites = sites

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not scope["path"].startswith(PREFIX):
            headers = dict(scope["headers"])
            host = headers.get(b"host", b"").decode("latin-1").partition(":")[0].lower()
            if host in self.sites:
                path = PREFIX + host + scope["path"]
                scope = {**scope, "path": path, "raw_path": path.encode()}
        await self.app(scope, receive, send)
