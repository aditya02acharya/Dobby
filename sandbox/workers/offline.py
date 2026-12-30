"""Serves a workspace folder to Chromium without a network.

Every request the page makes is answered here, from files or not at all. The origin is
http://localhost, so modules, fetch and storage behave as they would on a real site.
"""

import mimetypes
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from playwright.sync_api import Browser, BrowserContext, Route, WebSocketRoute, sync_playwright

ORIGIN = "http://localhost"
_LAUNCH_ARGUMENTS = ["--disable-dev-shm-usage", "--force-color-profile=srgb"]
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("font/woff2", ".woff2")


@dataclass
class OfflineSite:
    root: Path
    generated: dict[str, str] = field(default_factory=dict)  # path -> HTML made by a worker
    failures: list[dict[str, str]] = field(default_factory=list)

    def attach(self, context: BrowserContext) -> None:
        context.route("**/*", self._answer)
        context.route_web_socket("**/*", self._refuse_socket)

    def url(self, path: str) -> str:
        return f"{ORIGIN}/{quote(path)}"

    def _answer(self, route: Route) -> None:
        address = urlsplit(route.request.url)
        if address.scheme in ("data", "blob", "about"):
            route.continue_()
            return
        if f"{address.scheme}://{address.netloc}" != ORIGIN:
            self._fail(route.request.url, route.request.resource_type, "offline")
            route.abort("internetdisconnected")
            return
        path = unquote(address.path).lstrip("/")
        if path in self.generated:
            route.fulfill(body=self.generated[path], content_type="text/html; charset=utf-8")
            return
        file = self._find(path)
        if file is None:
            if path != "favicon.ico":  # asked for by the browser, not by the page
                self._fail(route.request.url, route.request.resource_type, "missing")
            route.fulfill(status=404, body="Not found")
            return
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/json", "image/svg+xml"):
            kind += "; charset=utf-8"
        route.fulfill(body=file.read_bytes(), content_type=kind)

    def _find(self, path: str) -> Path | None:
        file = (self.root / path).resolve()
        if file.is_dir():
            file = file / "index.html"
        inside = file.is_relative_to(self.root.resolve())
        return file if inside and file.is_file() else None

    def _refuse_socket(self, socket: WebSocketRoute) -> None:
        self._fail(socket.url, "websocket", "offline")
        socket.close()

    def _fail(self, url: str, kind: str, reason: str) -> None:
        failure = {"url": url[:500], "kind": kind, "reason": reason}
        if failure not in self.failures:
            self.failures.append(failure)


@contextmanager
def chromium() -> Generator[Browser]:
    with sync_playwright() as playwright:
        # Chromium's own sandbox needs privileges this container gives nobody.
        browser = playwright.chromium.launch(chromium_sandbox=False, args=_LAUNCH_ARGUMENTS)
        try:
            yield browser
        finally:
            browser.close()
