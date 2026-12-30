"""SearXNG: our own instance, which asks public search engines and needs no key."""

from typing import Any, override

import httpx2

from .provider import CouldNotSearch, Found, Provider, Wanted, ask, read_hits, with_sites

_NO_JSON = "It refuses JSON answers. Add json to search.formats in searxng/settings.yml."
_PROBE_SECONDS = 5  # the system page is not kept waiting
# Its bot detection wants to know for whom it searches, and logs an error with every search when
# nobody says. It is always for us, the one neighbour that can reach it.
_ASKED_BY = {"X-Real-IP": "127.0.0.1", "X-Forwarded-For": "127.0.0.1"}


class SearXNG(Provider):
    key = "searxng"

    def __init__(self, client: httpx2.AsyncClient, url: str) -> None:
        self._client = client
        self._url = url.rstrip("/") + "/search"

    @override
    async def close(self) -> None:
        await self._client.aclose()

    @override
    async def search(self, wanted: Wanted) -> Found:
        request = self._client.build_request(
            "GET",
            self._url,
            params={"q": with_sites(wanted), "format": "json"},
            headers=_ASKED_BY,
        )
        try:
            answer = await ask(self._client, request)
        except CouldNotSearch as error:
            if "(403)" in str(error):
                raise CouldNotSearch(_NO_JSON) from error
            raise
        hits = read_hits(answer.get("results"), snippet="content", date="publishedDate")
        problem = _silent_engines(answer.get("unresponsive_engines"))
        if not hits and problem:
            # It answers "no results" in the same way when every engine blocked it.
            raise CouldNotSearch(problem)
        return Found(hits, problem)

    @override
    async def probe(self) -> str:
        """An empty query is refused with 403 when JSON is off and with 400 when all is well."""
        try:
            response = await self._client.get(
                self._url,
                params={"q": "", "format": "json"},
                headers=_ASKED_BY,
                timeout=_PROBE_SECONDS,
            )
        except httpx2.HTTPError as error:
            raise CouldNotSearch("It could not be reached.") from error
        if response.status_code == httpx2.codes.FORBIDDEN:
            raise CouldNotSearch(_NO_JSON)
        if response.status_code != httpx2.codes.BAD_REQUEST:
            raise CouldNotSearch(f"It answered with {response.status_code}.")
        return "Running. Whether the engines it asks let it in shows only in a search."


def _silent_engines(listed: Any) -> str:
    """Pairs of name and reason, as in [["google", "CAPTCHA"]]."""
    engines = [
        f"{entry[0]} ({entry[1]})" if len(entry) > 1 else str(entry[0])
        for entry in listed or []
        if isinstance(entry, list) and entry
    ]
    return f"These search engines did not answer: {', '.join(engines)}." if engines else ""
