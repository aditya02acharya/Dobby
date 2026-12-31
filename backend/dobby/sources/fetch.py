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
from dobby.core.addresses import AddressRefused, BadAddress, NameNotFound, PrivateHosts, read_target
from dobby.core.clock import Clock
from dobby.core.domains import belongs_to, refusal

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
_ROBOTS_SECONDS = 10
_NO_ANSWER = (TimeoutError, httpx2.HTTPError, httpx2.InvalidURL)
_ROBOTS_FRESH_SECONDS = 3600
_ROBOTS_ASK_AGAIN_SECONDS = 600  # after a site could not say what its rules are
_SERVER_ERROR = 500
_MOST_ROBOTS = 500  # sites whose rules are remembered


class Fetcher:
    """`transport` is what keeps requests out of private networks: see `GuardedTransport`.

    What comes from one of the `private_hosts`, such as a company wiki, is marked as private.
    """

    def __init__(
        self,
        transport: httpx2.AsyncBaseTransport,
        clock: Clock,
        *,
        private_hosts: PrivateHosts | None = None,
        max_bytes: int = 30 * MEGABYTE,
        seconds: float = 45,
    ) -> None:
        self._clock = clock
        self._private_hosts = private_hosts or PrivateHosts.read([])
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
        # None in place of the rules: the site could not be asked, so nothing is read from it.
        self._robots: OrderedDict[str, tuple[float, Robots | None]] = OrderedDict()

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
        robots = await self._rules(url)
        if robots is None:
            raise FetchStopped(
                FetchOutcome.UNREACHABLE,
                f"{read_target(url).host} could not say whether automated readers may read it: "
                "its robots.txt gave a server error or no answer. Until it does, nothing is read "
                "from there. Try again in ten minutes, or use another source.",
            )
        if not robots.allow(url):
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
                private=self._private_hosts.include(read_target(url)),
            )

    async def _rules(self, url: str) -> Robots | None:
        """The site's rules for us, or None while it cannot say what they are."""
        target = read_target(url)
        site = f"{target.scheme}://{target.host}:{target.port}"
        now = self._clock.monotonic()
        read_at, robots = self._robots.get(site, (None, None))
        fresh = _ROBOTS_ASK_AGAIN_SECONDS if robots is None else _ROBOTS_FRESH_SECONDS
        if read_at is None or now - read_at > fresh:
            robots = await self._read_robots(urljoin(url, "/robots.txt"))
            self._robots[site] = (now, robots)
            if len(self._robots) > _MOST_ROBOTS:
                self._robots.popitem(last=False)
        return robots

    async def _read_robots(self, url: str) -> Robots | None:
        """As RFC 9309 has it: a file that is not there (4xx) forbids nothing, and a site that
        cannot answer (5xx, no connection, no reply in time) is to be left alone for now.

        A site that may not be contacted at all raises, as opening its page would.
        """
        asked = read_target(url).host
        here = url
        try:
            async with asyncio.timeout(_ROBOTS_SECONDS):
                for _ in range(_MOST_REDIRECTS):
                    host = read_target(here).host
                    if host != asked and not belongs_to(host, [asked]):
                        break  # elsewhere may be a site that the job must not use
                    async with self._client.stream("GET", here) as response:
                        if onward := _redirect(response, here):
                            here = onward
                            continue
                        if response.status_code >= _SERVER_ERROR:
                            return None
                        check_status(response, self._clock.now())
                        data = await read_body(response, MEGABYTE)
                    return Robots.parse(data.decode("utf-8", "replace"), PRODUCT)
        except FetchStopped:
            pass  # the site answered, and it has no such file for us
        except AddressRefused, NameNotFound:
            if here == url:
                raise
        except _NO_ANSWER:
            return None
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
