"""Shows websites that an agent made, without trusting them.

The page runs in a frame that has no access to ours, and a browser sends no cookies for what such
a frame loads. So the first request, which has the cookie, leads to an address with a token in it.
The token opens this one version for a few hours, and nothing else.
"""

import asyncio
import base64
import hashlib
import hmac
import re
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta

from dobby.core.clock import Clock
from dobby.core.crypto import KeyRing
from dobby.core.errors import Forbidden, NotFound

from .exports.packages import Package, read_package
from .formats import WEB_PAGES, ending
from .originals import Originals, printable
from .pages import start_page

_LIFETIME = timedelta(hours=4)
_TOKEN = re.compile(r"([0-9]{1,12})-([A-Za-z0-9_-]{43})")
_KEPT = 3  # sites in memory, since a page asks for its files one after the other
_KEPT_FOR = timedelta(minutes=5)
_PURPOSE = b"dobby site preview"  # so that this key is of no use for anything else


@dataclass(frozen=True)
class Site:
    files: Package
    start: str
    loaded_at: datetime

    def file(self, path: str) -> bytes:
        for name in (path, f"{path.rstrip('/')}/index.html" if path else self.start):
            if name in self.files:
                return self.files[name]
        raise NotFound(f"This website has no file “{path[:200]}”.")


class Sites:
    def __init__(self, originals: Originals, clock: Clock, keys: KeyRing) -> None:
        self._originals = originals
        self._clock = clock
        self._keys = keys
        self._sites: OrderedDict[tuple[str, int], Site] = OrderedDict()

    async def open(self, deliverable_id: str, version: int) -> Site:
        """The pages as they are delivered, with their source notes."""
        key, now = (deliverable_id, version), self._clock.now()
        site = self._sites.get(key)
        if site is None or now - site.loaded_at > _KEPT_FOR:
            original = (await self._originals.load(deliverable_id, version)).original
            suffix = ending(original.filename)
            if suffix not in WEB_PAGES | {".zip"}:
                raise NotFound(f"{original.filename} is not a website.")
            data = (await printable(original)).file.data
            if suffix == ".zip":
                files = await asyncio.to_thread(read_package, data)
            else:
                files = {"index.html": data}
            start = start_page(list(files))
            if start is None:
                raise NotFound(f"{original.filename} has no page to start from.")
            site = self._sites[key] = Site(files, start, now)
        self._sites.move_to_end(key)
        while len(self._sites) > _KEPT:
            self._sites.popitem(last=False)
        return site

    def token(self, deliverable_id: str, version: int) -> str:
        until = int((self._clock.now() + _LIFETIME).timestamp())
        return f"{until}-{self._signature(deliverable_id, version, until)}"

    def check(self, token: str, deliverable_id: str, version: int) -> None:
        parts = _TOKEN.fullmatch(token)
        until = int(parts[1]) if parts else 0
        expected = self._signature(deliverable_id, version, until)
        valid = parts and hmac.compare_digest(parts[2], expected)
        if not valid or until < self._clock.now().timestamp():
            raise Forbidden("This preview has expired. Load the page again.")

    def _signature(self, deliverable_id: str, version: int, until: int) -> str:
        message = f"{deliverable_id}/{version}/{until}".encode()
        digest = hmac.new(self._key(), message, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode().rstrip("=")

    def _key(self) -> bytes:
        """Derived from the installation's master key, which every API process reads from the
        same file. So a preview outlives a restart and opens whichever process is asked."""
        _, master = self._keys.current()
        return hmac.new(master, _PURPOSE, hashlib.sha256).digest()
