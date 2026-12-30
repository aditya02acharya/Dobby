"""Getting one page or file from the web, safely and politely."""

import asyncio
from collections import OrderedDict
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace
from http.cookiejar import CookieJar, DefaultCookiePolicy
from urllib.parse import urldefrag, urljoin
from weakref import WeakValueDictionary

import httpx2

from dobby import __version__
from dobby.contract import EffectiveLimits
from dobby.core.clock import Clock

from .addresses import AddressRefused, BadAddress, NameNotFound, read_target
from .domains import belongs_to, refusal
from .fetched import Fetched, FetchOutcome, FetchStopped
from .response import ACCEPT_ENCODING, MEGABYTE, check_status, content_type, read_body
from .robots import Robots

PRODUCT = "Dobby"
USER_AGENT = f"Mozilla/5.0 (compatible; {PRODUCT}/{__version__}; AI agent reading for a person)"
"""Says what we are and never pretends to be a browser. Sites may decide about us by it."""

_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/pdf,text/*;q=0.9,*/*;q=0.5",
    "Accept-Language": "en;q=0.8,*;q=0.5",
    "Accept-Encoding": ACCEPT_ENCODING,
}
_MOST_REDIRECTS = 6
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_AT_ONCE_PER_HOST = 2
_ROBOTS_SECONDS = 5
_NOT_READ = (
    TimeoutError,
    httpx2.HTTPError,
    httpx2.InvalidURL,
    FetchStopped,
    AddressRefused,
    NameNotFound,
)
_ROBOTS_FRESH_SECONDS = 3600
_MOST_ROBOTS = 500  # sites whose rules are remembered


class Fetcher:
    """`transport` is what keeps requests out of private networks: see `GuardedTransport`."""

    def __init__(
        self,
        transport: httpx2.AsyncBaseTransport,
        clock: Clock,
        *,
        max_bytes: int = 30 * MEGABYTE,
        seconds: float = 45,
    ) -> None:
        self._clock = clock
        self._max_bytes = max_bytes
        self._seconds = seconds
        self._client = httpx2.AsyncClient(
            transport=transport,
            headers=_HEADERS,
            # Nothing that one job was given is carried into the next.
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),
            follow_redirects=False,  # each one is checked like a new address
            trust_env=False,
            timeout=httpx2.Timeout(20, connect=10),
        )
        self._visits: WeakValueDictionary[str, asyncio.Semaphore] = WeakValueDictionary()
        self._robots: OrderedDict[str, tuple[float, Robots]] = OrderedDict()

    async def close(self) -> None:
        await self._client.aclose()

    async def get(self, url: str, *, limits: EffectiveLimits) -> Fetched:
        """Never raises for anything the web can do."""
        here = url.strip()
        for _ in range(_MOST_REDIRECTS + 1):
            step = await self._step(here, limits)
            if isinstance(step, Fetched):
                return replace(step, url=url)
            here = step
        message = "The page kept redirecting without arriving anywhere."
        return Fetched(FetchOutcome.UNREACHABLE, url, here, message)

    async def _step(self, url: str, limits: EffectiveLimits) -> Fetched | str:
        """The page, or the address it redirects to."""

        def failed(outcome: FetchOutcome, message: str) -> Fetched:
            return Fetched(outcome, url, url, message)

        try:
            host = read_target(url).host
        except BadAddress as error:
            return failed(FetchOutcome.BAD_ADDRESS, str(error))
        except AddressRefused as error:
            return failed(FetchOutcome.PRIVATE_ADDRESS, str(error))
        url = urldefrag(url).url
        if reason := refusal(url, limits):
            return failed(FetchOutcome.REFUSED_BY_LIMITS, reason)
        try:
            async with self._turn(host), asyncio.timeout(self._seconds):
                return await self._visit(url)
        except FetchStopped as stop:
            return Fetched(
                stop.outcome,
                url,
                url,
                stop.message,
                status_code=stop.status_code,
                retry_after=stop.retry_after,
            )
        except AddressRefused as error:
            return failed(FetchOutcome.PRIVATE_ADDRESS, str(error))
        except NameNotFound:
            message = f"{host} could not be found. Check the address for a mistake."
            return failed(FetchOutcome.UNREACHABLE, message)
        except TimeoutError, httpx2.TimeoutException:
            return failed(FetchOutcome.TIMED_OUT, f"{host} did not deliver the page in time.")
        except (httpx2.HTTPError, httpx2.InvalidURL) as error:
            message = f"{host} could not be reached: {error or type(error).__name__}"
            return failed(FetchOutcome.UNREACHABLE, message)

    @asynccontextmanager
    async def _turn(self, host: str) -> AsyncGenerator[None]:
        """At most a few requests at a time to one host, however many agents ask."""
        turns = self._visits.get(host)
        if turns is None:
            turns = self._visits[host] = asyncio.Semaphore(_AT_ONCE_PER_HOST)
        async with turns:
            yield

    async def _visit(self, url: str) -> Fetched | str:
        if not await self._may_read(url):
            raise FetchStopped(
                FetchOutcome.DISALLOWED_BY_SITE,
                f"{read_target(url).host} asks automated readers to stay away from this page "
                "(robots.txt). A person can save the page and add it as a file.",
            )
        async with self._client.stream("GET", url) as response:
            if onward := _redirect(response, url):
                return onward
            check_status(response, self._clock.now())
            media_type, charset = content_type(response)
            return Fetched(
                FetchOutcome.OK,
                url,
                url,
                status_code=response.status_code,
                media_type=media_type,
                charset=charset,
                data=await read_body(response, self._max_bytes),
            )

    async def _may_read(self, url: str) -> bool:
        target = read_target(url)
        site = f"{target.scheme}://{target.host}:{target.port}"
        now = self._clock.monotonic()
        read_at, robots = self._robots.get(site, (None, Robots()))
        if read_at is None or now - read_at > _ROBOTS_FRESH_SECONDS:
            robots = await self._read_robots(urljoin(url, "/robots.txt"))
            self._robots[site] = (now, robots)
            if len(self._robots) > _MOST_ROBOTS:
                self._robots.popitem(last=False)
        return robots.allow(url)

    async def _read_robots(self, url: str) -> Robots:
        """A file that is missing, or that cannot be read just now, forbids nothing."""
        asked = read_target(url).host
        try:
            async with asyncio.timeout(_ROBOTS_SECONDS):
                for _ in range(_MOST_REDIRECTS):
                    host = read_target(url).host
                    if host != asked and not belongs_to(host, [asked]):
                        break  # elsewhere may be a site that the job must not use
                    async with self._client.stream("GET", url) as response:
                        if onward := _redirect(response, url):
                            url = onward
                            continue
                        check_status(response, self._clock.now())
                        data = await read_body(response, MEGABYTE)
                    return Robots.parse(data.decode("utf-8", "replace"), PRODUCT)
        except _NOT_READ:
            pass
        return Robots()


def _redirect(response: httpx2.Response, url: str) -> str:
    """Where the answer sends us, or ""."""
    onward = response.headers.get("Location", "")
    if response.status_code not in _REDIRECTS or not onward:
        return ""
    try:
        return urljoin(url, onward)
    except ValueError as error:
        message = f"{read_target(url).host} redirects to an address that makes no sense."
        raise FetchStopped(FetchOutcome.UNREACHABLE, message) from error
