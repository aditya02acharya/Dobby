"""Asking the providers in turn, and holding what they find to the job's limits."""

import logging
from collections.abc import Iterable, Sequence

from dobby.contract import EffectiveLimits, SearchProvider, SourceMode
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, LimitReached
from dobby.sources.domains import refusal
from dobby.sources.window import Window

from .demonstration import Demonstration
from .provider import CouldNotSearch, Provider, Wanted
from .results import Dropped, ProviderError, SearchHit, SearchResult, SearchStatus

log = logging.getLogger(__name__)

EVERY_PROVIDER = ("tavily", "exa", "brave", "searxng")
"""In the order they are asked: those with a key are more reliable than scraped engines."""

_LONGEST_QUERY = 400  # characters; what the strictest of them accepts
_MOST_HITS = 20


class Search:
    def __init__(
        self, providers: Sequence[Provider], clock: Clock, demo: Demonstration | None = None
    ) -> None:
        self._providers = providers
        self._clock = clock
        self._demo = demo
        self._last: dict[str, tuple[bool, str]] = {}  # how the latest search went, by provider

    async def close(self) -> None:
        for provider in self._providers:
            await provider.close()
        if self._demo:
            await self._demo.provider.close()

    async def search(self, query: str, *, limits: EffectiveLimits, count: int = 8) -> SearchResult:
        """Raises `LimitReached` when the job may use supplied documents only."""
        if limits.source_mode == SourceMode.SUPPLIED_ONLY:
            raise LimitReached("This job uses supplied documents only, so the web is not searched.")
        query = " ".join(query.split())[:_LONGEST_QUERY]
        if not query:
            raise Invalid("The search has no words in it.")
        providers = self._providers
        if self._demo and await self._demo.is_on():
            providers = [self._demo.provider]
        if not providers:
            error = ProviderError("search", "No search provider is set up. See the system page.")
            return SearchResult(query, SearchStatus.FAILED, errors=[error])
        now = self._clock.now()
        window = Window.of(limits, now)
        wanted = Wanted(
            query,
            min(max(count, 1) + 4, _MOST_HITS),  # a few more, as some may be left out
            now,
            after=window.after,
            before=window.before,
            sites=limits.allowed_domains,
            excluded_sites=limits.blocked_domains,
        )
        return await self._ask_in_turn(providers, wanted, limits, window, count)

    async def _ask_in_turn(
        self,
        providers: Sequence[Provider],
        wanted: Wanted,
        limits: EffectiveLimits,
        window: Window,
        count: int,
    ) -> SearchResult:
        errors: list[ProviderError] = []
        nothing: SearchResult | None = None
        for provider in providers:
            try:
                found = await provider.search(wanted)
            except CouldNotSearch as error:
                log.warning("Search with %s failed: %s", provider.key, error)
                self._last[provider.key] = (False, str(error))
                errors.append(ProviderError(provider.key, str(error)))
                continue
            self._last[provider.key] = (True, found.problem)
            if found.problem:
                errors.append(ProviderError(provider.key, found.problem))
            kept, dropped = _sift(found.hits, limits, window)
            result = SearchResult(
                wanted.query,
                SearchStatus.OK if kept else SearchStatus.EMPTY,
                hits=kept[:count],
                provider=provider.key,
                errors=tuple(errors),
                dropped=dropped,
                undated=sum(hit.published_at is None for hit in kept[:count])
                if window.is_limited
                else 0,
            )
            if kept:
                return result
            nothing = nothing or result  # another provider may know more, so go on
        if nothing:
            return SearchResult(
                wanted.query,
                SearchStatus.EMPTY,
                provider=nothing.provider,
                errors=tuple(errors),
                dropped=nothing.dropped,
            )
        return SearchResult(wanted.query, SearchStatus.FAILED, errors=tuple(errors))

    async def health(self) -> list[SearchProvider]:
        """For the system page. Costs nothing: services that charge for a search are not called.

        For those it says how their latest search went, which only this process knows about.
        """
        configured = {provider.key: provider for provider in self._providers}
        return [
            await self._health(configured[key])
            if key in configured
            else SearchProvider(key=key, configured=False, healthy=None)
            for key in EVERY_PROVIDER
        ]

    async def _health(self, provider: Provider) -> SearchProvider:
        def state(healthy: bool | None, detail: str) -> SearchProvider:
            return SearchProvider(key=provider.key, configured=True, healthy=healthy, detail=detail)

        try:
            detail = await provider.probe()
        except CouldNotSearch as error:
            return state(False, str(error))
        worked, problem = self._last.get(provider.key, (None, ""))
        if worked is None:
            return state(None if detail is None else True, detail or "Not used yet.")
        return state(worked, problem or "The latest search worked.")


def _sift(
    hits: Iterable[SearchHit], limits: EffectiveLimits, window: Window
) -> tuple[list[SearchHit], Dropped]:
    kept: dict[str, SearchHit] = {}
    later = old = elsewhere = 0
    for hit in hits:
        if refusal(hit.url, limits):
            elsewhere += 1
        elif window.is_later(hit.published_at):
            later += 1
        elif window.is_too_old(hit.published_at):
            old += 1
        else:
            kept.setdefault(hit.url, hit)
    return list(kept.values()), Dropped(later, old, elsewhere)
