"""Search services that need a key: Tavily, Exa and Brave."""

import html
import re
from dataclasses import replace
from datetime import date
from typing import Any, override

import httpx2

from .provider import Found, Provider, Wanted, ask, read_hits, with_sites

_TAG = re.compile(r"</?[a-z]+>")


class Tavily(Provider):
    key = "tavily"

    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        self._client = client
        self._headers = {"Authorization": f"Bearer {api_key}"}

    @override
    async def close(self) -> None:
        await self._client.aclose()

    @override
    async def search(self, wanted: Wanted) -> Found:
        body: dict[str, Any] = {
            "query": wanted.query,
            "max_results": min(wanted.count, 20),
            "include_domains": list(wanted.sites),
            "exclude_domains": list(wanted.excluded_sites),
        }
        if wanted.after:
            body["start_date"] = wanted.after.date().isoformat()
        if wanted.before:
            body["end_date"] = wanted.before.date().isoformat()
        request = self._client.build_request(
            "POST", "https://api.tavily.com/search", json=body, headers=self._headers
        )
        answer = await ask(self._client, request)
        return Found(read_hits(answer.get("results"), snippet="content", date="published_date"))

    @override
    async def probe(self) -> None:
        return None


class Exa(Provider):
    key = "exa"

    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        self._client = client
        self._headers = {"x-api-key": api_key}

    @override
    async def close(self) -> None:
        await self._client.aclose()

    @override
    async def search(self, wanted: Wanted) -> Found:
        body: dict[str, Any] = {
            "query": wanted.query,
            "numResults": wanted.count,
            "contents": {"text": {"maxCharacters": 500}},
        }
        if wanted.sites:
            body["includeDomains"] = list(wanted.sites)
        elif wanted.excluded_sites:  # it accepts one of the two
            body["excludeDomains"] = list(wanted.excluded_sites)
        if wanted.after:
            body["startPublishedDate"] = wanted.after.isoformat()
        if wanted.before:
            body["endPublishedDate"] = wanted.before.isoformat()
        request = self._client.build_request(
            "POST", "https://api.exa.ai/search", json=body, headers=self._headers
        )
        answer = await ask(self._client, request)
        return Found(read_hits(answer.get("results"), snippet="text", date="publishedDate"))

    @override
    async def probe(self) -> None:
        return None


class Brave(Provider):
    key = "brave"

    def __init__(self, client: httpx2.AsyncClient, api_key: str) -> None:
        self._client = client
        self._headers = {"X-Subscription-Token": api_key, "Accept": "application/json"}

    @override
    async def close(self) -> None:
        await self._client.aclose()

    @override
    async def search(self, wanted: Wanted) -> Found:
        params: dict[str, Any] = {
            "q": with_sites(wanted),
            "count": min(wanted.count, 20),
            "text_decorations": "false",
        }
        if wanted.after or wanted.before:
            params["freshness"] = _window(wanted)
        request = self._client.build_request(
            "GET",
            "https://api.search.brave.com/res/v1/web/search",
            params=params,
            headers=self._headers,
        )
        answer = await ask(self._client, request)
        web = answer.get("web")  # missing when there are no results
        items = web.get("results") if isinstance(web, dict) else []
        hits = read_hits(items, snippet="description", date="page_age")
        return Found([replace(hit, snippet=_unmarked(hit.snippet)) for hit in hits])

    @override
    async def probe(self) -> None:
        return None


def _window(wanted: Wanted) -> str:
    """Brave wants both ends."""
    first = wanted.after.date() if wanted.after else date(1990, 1, 1)
    return f"{first}to{(wanted.before or wanted.now).date()}"


def _unmarked(snippet: str) -> str:
    return html.unescape(_TAG.sub("", snippet))
