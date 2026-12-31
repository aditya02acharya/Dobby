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
from .originals import Originals
from .pages import start_page

_LIFETIME = timedelta(hours=4)
_TOKEN = re.compile(r"([0-9]{1,12})-([A-Za-z0-9_-]{43})")
# In memory, since a page asks for its files one after the other.
_KEPT = 3  # sites
_KEPT_BYTES = 200 * 1024 * 1024  # of all of them; one that is larger is kept alone
_KEPT_FOR = timedelta(minutes=5)
_PURPOSE = b"dobby site preview"  # so that this key is of no use for anything else


@dataclass(frozen=True)
class Site:
    files: Package
    start: str
    loaded_at: datetime

    @property
    def size(self) -> int:
        return sum(map(len, self.files.values()))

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
        self._reading = asyncio.Lock()  # so that two who ask at once share one

    async def open(self, deliverable_id: str, version: int) -> Site:
        """The pages as they are delivered, with their source notes."""
        key = (deliverable_id, version)
        if site := self._at_hand(key):
            return site
        async with self._reading:
            if site := self._at_hand(key):  # somebody else asked for it at the same moment
                return site
            if self._size > _KEPT_BYTES:  # no room for a second one of that size
                self._sites.clear()
            files, start = await self._read(deliverable_id, version)
            site = self._sites[key] = Site(files, start, self._clock.now())
            while len(self._sites) > 1 and (len(self._sites) > _KEPT or self._size > _KEPT_BYTES):
                self._sites.popitem(last=False)
            return site

    def _at_hand(self, key: tuple[str, int]) -> Site | None:
        site = self._sites.get(key)
        if site is None:
            return None
        if self._clock.now() - site.loaded_at > _KEPT_FOR:
            del self._sites[key]
            return None
        self._sites.move_to_end(key)
        return site

    @property
    def _size(self) -> int:
        return sum(site.size for site in self._sites.values())

    async def _read(self, deliverable_id: str, version: int) -> tuple[Package, str]:
        """Its files, and the page to start from."""
        original = (await self._originals.load(deliverable_id, version)).original
        suffix = ending(original.filename)
        if suffix not in WEB_PAGES | {".zip"}:
            raise NotFound(f"{original.filename} is not a website.")
        data = (await self._originals.printable(original)).file.data
        if suffix == ".zip":
            files = await self._originals.one_at_a_time(read_package, data)
        else:
            files = {"index.html": data}
        start = start_page(list(files))
        if start is None:
            raise NotFound(f"{original.filename} has no page to start from.")
        return files, start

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
