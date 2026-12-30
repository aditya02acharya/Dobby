"""What every search provider has in common."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx2

from dobby.sources.addresses import AddressRefused, NameNotFound
from dobby.sources.extraction.dates import read_date
from dobby.sources.extraction.writer import tidy

from .results import SearchHit

_LONGEST_TITLE = 300
_LONGEST_SNIPPET = 1000


@dataclass(frozen=True)
class Wanted:
    """A search, with those limits that some providers can apply themselves.

    They are asked to, for better results. Whether they did is checked afterwards all the same.
    """

    query: str
    count: int
    now: datetime
    after: datetime | None = None
    before: datetime | None = None
    sites: Sequence[str] = ()
    excluded_sites: Sequence[str] = ()


@dataclass(frozen=True)
class Found:
    hits: Sequence[SearchHit]
    problem: str = ""  # part of the search did not work


class CouldNotSearch(Exception):
    """The message says why, for the person who runs Dobby."""


class Provider(Protocol):
    key: str

    async def close(self) -> None: ...

    async def search(self, wanted: Wanted) -> Found:
        """Raises `CouldNotSearch`. No hits means that it looked and found nothing."""
        ...

    async def probe(self) -> str | None:
        """Raises `CouldNotSearch` too. None: it can only be known by paying for a search."""
        ...


async def ask(client: httpx2.AsyncClient, request: httpx2.Request) -> dict[str, Any]:
    """The JSON object that the provider answers with."""
    try:
        response = await client.send(request)
    except httpx2.TimeoutException as error:
        raise CouldNotSearch("It did not answer in time.") from error
    except (httpx2.HTTPError, NameNotFound, AddressRefused) as error:
        raise CouldNotSearch("It could not be reached.") from error
    if not response.is_success:
        raise CouldNotSearch(_reason(response.status_code))
    try:
        answer = response.json()
    except ValueError as error:
        raise CouldNotSearch("It did not answer with JSON.") from error
    if not isinstance(answer, dict):
        raise CouldNotSearch("It gave an answer that makes no sense.")
    return answer


def _reason(status: int) -> str:
    match status:
        case 401 | 403:
            return f"It does not accept the key ({status})."
        case 402 | 432 | 433:
            return f"The credit or plan is used up ({status})."
        case 429:
            return "It is getting too many requests, or the monthly allowance is used up (429)."
    return f"It answered with an error ({status})."


def read_hits(items: Any, *, snippet: str, date: str) -> list[SearchHit]:
    """`snippet` and `date` are what this provider calls them. Entries without a URL are skipped."""
    hits = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            continue
        written = item.get(date)
        hits.append(
            SearchHit(
                url=item["url"],
                title=tidy(str(item.get("title") or item["url"]))[:_LONGEST_TITLE],
                snippet=tidy(str(item.get(snippet) or ""))[:_LONGEST_SNIPPET],
                published_at=read_date(written) if isinstance(written, str) else None,
            )
        )
    return hits


def with_sites(wanted: Wanted, most: int = 5) -> str:
    """The query with `site:` words, for engines that have no other way to say it."""
    if not wanted.sites or len(wanted.sites) > most:
        return wanted.query
    return f"{wanted.query} {' OR '.join(f'site:{site}' for site in wanted.sites)}"
