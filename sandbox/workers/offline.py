"""Serves a workspace folder to Chromium without a network.

Every request the page makes is answered here, from files or not at all. A page is opened in one of
three ways: as a site at http://localhost, where modules, fetch and storage behave as on a real
one; in a frame, with the policy that the web app's preview sends; or from disk.
"""

import mimetypes
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from playwright.sync_api import (
    Browser,
    BrowserContext,
    BrowserType,
    Page,
    Request,
    Route,
    WebSocketRoute,
    sync_playwright,
)
from playwright.sync_api import Error as BrowserError
from report import NotStarted

ORIGIN = "http://localhost"
_LAUNCH_ARGUMENTS = ["--disable-dev-shm-usage", "--force-color-profile=srgb"]
_NOT_STARTED = (
    "The browser of the sandbox did not start. The machine may be too busy or short of memory."
)
_AROUND = "dobby-preview"  # the page that holds the frame
_FRAME_PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Preview</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>*{{margin:0}}iframe{{display:block;border:0;width:100vw;height:100vh}}</style>
<iframe name="{name}" title="Preview" sandbox="{sandbox}" src="{address}"></iframe></html>"""
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("font/woff2", ".woff2")


@dataclass
class OfflineSite:
    root: Path
    generated: dict[str, str] = field(default_factory=dict)  # path -> HTML made by a worker
    failures: list[dict[str, str]] = field(default_factory=list)
    from_disk: bool = False
    headers: dict[str, str] = field(default_factory=dict)  # sent with every file

    def attach(self, context: BrowserContext) -> None:
        context.route("**/*", self._answer)
        context.route_web_socket("**/*", self._refuse_socket)
        context.on("requestfailed", self._refused_by_policy)

    def url(self, path: str) -> str:
        return self.address(quote(path))

    def address(self, relative: str) -> str:
        """Where a link leads. Unlike a path it may carry a query and a fragment."""
        base = self.root.as_uri() if self.from_disk else ORIGIN
        return f"{base}/{relative.lstrip('/')}"

    def framed(self, path: str, sandbox: str, policy: str) -> str:
        """The address of a page that shows this one in a frame, as the web app does."""
        # Scripts loaded as modules by a page without an origin of its own need the second header.
        self.headers = {"Content-Security-Policy": policy, "Access-Control-Allow-Origin": "*"}
        self.generated[_AROUND] = _FRAME_PAGE.format(
            name=_AROUND, sandbox=escape(sandbox), address=escape(f"/{quote(path)}")
        )
        return f"{ORIGIN}/{_AROUND}"

    @property
    def frame_name(self) -> str:
        return _AROUND if _AROUND in self.generated else ""

    def has(self, address: str) -> bool:
        """Whether an address that a link leads to is one of the files."""
        return self._find(self._path(address)) is not None

    def _path(self, address: str) -> str:
        path = unquote(urlsplit(address).path)
        if self.from_disk:
            place = Path(path)
            return str(place.relative_to(self.root)) if place.is_relative_to(self.root) else ".."
        return path.lstrip("/")

    def _answer(self, route: Route) -> None:
        address = urlsplit(route.request.url)
        if address.scheme in ("data", "blob", "about"):
            route.continue_()
            return
        ours = "file" if self.from_disk else "http"
        if address.scheme != ours or (ours == "http" and address.netloc != "localhost"):
            self._fail(route.request, "offline")
            route.abort("internetdisconnected")
            return
        path = self._path(route.request.url)
        if path in self.generated:
            route.fulfill(body=self.generated[path], content_type="text/html; charset=utf-8")
            return
        file = self._find(path)
        if file is None:
            if path != "favicon.ico":  # asked for by the browser, not by the page
                self._fail(route.request, "missing")
            if self.from_disk:
                route.abort("addressunreachable")
            else:
                route.fulfill(status=404, body="Not found")
            return
        if self.from_disk:
            route.continue_()
            return
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind in ("application/json", "image/svg+xml"):
            kind += "; charset=utf-8"
        headers = {**self.headers, "Content-Type": kind}
        route.fulfill(body=file.read_bytes(), headers=headers)

    def _find(self, path: str) -> Path | None:
        file = (self.root / path).resolve()
        if file.is_dir():
            file = file / "index.html"
        inside = file.is_relative_to(self.root.resolve())
        return file if inside and file.is_file() else None

    def _refuse_socket(self, socket: WebSocketRoute) -> None:
        self._note(socket.url, "websocket", "offline")
        socket.close()

    def _refused_by_policy(self, request: Request) -> None:
        """A request to outside that the page's policy stops never gets as far as `_answer`."""
        if request.failure == "csp" and not request.url.startswith(f"{ORIGIN}/"):
            self._fail(request, "offline")

    def _fail(self, request: Request, reason: str) -> None:
        self._note(request.url, request.resource_type, reason)

    def _note(self, url: str, kind: str, reason: str) -> None:
        failure = {"url": url[:500], "kind": kind, "reason": reason}
        if failure not in self.failures:
            self.failures.append(failure)


def _started(chromium: BrowserType, *, again: bool = True) -> Browser:
    """On a busy machine the first start can fail, and the second then usually does not."""
    try:
        # Chromium's own sandbox needs privileges this container gives nobody.
        browser = chromium.launch(chromium_sandbox=False, args=_LAUNCH_ARGUMENTS)
        browser.new_page().close()  # a page is a program of its own, which can fail as well
        return browser
    except BrowserError as error:
        if again:
            return _started(chromium, again=False)
        raise NotStarted(_NOT_STARTED) from error


def new_page(context: BrowserContext) -> Page:
    """An empty page. It can crash as it starts, and what is to be shown has no part in that."""
    try:
        return context.new_page()
    except BrowserError as error:
        raise NotStarted(_NOT_STARTED) from error


@contextmanager
def chromium() -> Generator[Browser]:
    with sync_playwright() as playwright:
        browser = _started(playwright.chromium)
        try:
            yield browser
        finally:
            browser.close()
