"""Answer searches over the fixture pages in the shape of SearXNG's JSON API."""

import math
import re
from typing import Any

from .pages import Locate, Page

WORD = re.compile(r"[a-z0-9]+")
SITE = re.compile(r"\bsite:(\S+)")
COMMON = frozenset(
    re.findall(
        r"\w+",
        "a an and are as at be by did do does for from had has have how in is it its many much of "
        "on or that the this to was were what when where which who why will with",
    )
)
OUTAGE = "fixture-outage"  # in a query: pretend every engine failed
ENGINE = "fixture"


class FixtureSearch:
    def __init__(self, pages: list[Page]) -> None:
        self.index = [(page, _terms(page.words), set(_terms(page.title))) for page in pages]

    def answer(self, query: str, page_number: int, locate: Locate) -> dict[str, Any]:
        failed = OUTAGE in query
        found = [] if failed or page_number > 1 else self._rank(query)
        return {
            "query": query,
            "number_of_results": len(found),
            "results": [
                _result(page, score, position, locate)
                for position, (page, score) in enumerate(found, 1)
            ],
            "answers": [],
            "corrections": [],
            "infoboxes": [],
            "suggestions": [],
            # Real SearXNG reports outages only here; an empty result list looks the same.
            "unresponsive_engines": [[ENGINE, "timeout"]] if failed else [],
        }

    def _rank(self, query: str) -> list[tuple[Page, float]]:
        site = SITE.search(query)
        wanted = set(_terms(SITE.sub(" ", query)))
        # One stray word in common is not a match, so off-topic searches come back empty.
        needed = min(2, len(wanted))
        if not wanted and not site:
            return []
        scored = []
        for page, terms, title in self.index:
            matched = wanted.intersection(terms)
            if (site and not page.site.endswith(site[1])) or len(matched) < needed:
                continue
            score = sum(self._weight(term) * (2 if term in title else 1) for term in matched)
            scored.append((page, round(score, 3)))
        return sorted(scored, key=lambda pair: -pair[1])

    def _weight(self, term: str) -> float:
        """Rare words count for more."""
        containing = sum(term in terms for _, terms, _ in self.index)
        return math.log(1 + len(self.index) / containing)


def _terms(text: str) -> list[str]:
    """Lower-case words without plural endings, so "bus" finds "buses"."""
    words = (word for word in WORD.findall(text.lower()) if word not in COMMON)
    return [re.sub(r"(?<=[sxz])es$|(?<=[a-z]{2}[^s])s$", "", word) for word in words]


def _result(page: Page, score: float, position: int, locate: Locate) -> dict[str, Any]:
    return {
        "url": locate(page.site, page.path),
        "title": page.title,
        "content": page.summary,
        "publishedDate": f"{page.published}T00:00:00",
        "engine": ENGINE,
        "engines": [ENGINE],
        "positions": [position],
        "score": score,
        "category": "general",
        "template": "default.html",
        "thumbnail": None,
    }
