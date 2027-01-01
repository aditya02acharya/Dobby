"""Which sources a file names: `[^c12]` in a text, and `data-c="c12"` in a page."""

import json
import re
from collections.abc import Collection
from html.parser import HTMLParser

from dobby.evidence.marks import markers

from .formats import WEB_PAGES, ending

_CLAIM = re.compile(r"c(\d{1,9})")


def claims_in(filename: str, data: bytes, text: str) -> set[int]:
    """Numbers of the claims that the file names. `text`: its words."""
    named = set(markers(text))
    if ending(filename) in WEB_PAGES:
        numbers = map(_claim_number, _Elements(data).named)
        named |= {each for each in numbers if each is not None}
    return named


def unknown_sources(page: bytes, claims: Collection[int]) -> list[str]:
    """Numbers in `data-c` that name no claim of the job and no source that the page brings along.
    Whoever presses one finds nothing."""
    elements = _Elements(page)
    brought = elements.brought()
    return [
        name for name in elements.named if name not in brought and _claim_number(name) not in claims
    ]


class _Elements(HTMLParser):
    """Only those that stand in the page: not what a comment, an example or a script says."""

    def __init__(self, page: bytes) -> None:
        super().__init__()
        self.named: dict[str, None] = {}  # in their order
        self._sources: list[str] = []
        self._is_in_sources = False
        self.feed(page.decode("utf-8", "replace"))
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        self.named |= dict.fromkeys((given.get("data-c") or "").split())
        self._is_in_sources = tag == "script" and given.get("id") == "sources"

    def handle_data(self, data: str) -> None:
        if self._is_in_sources:
            self._sources.append(data)

    def handle_endtag(self, tag: str) -> None:
        self._is_in_sources &= tag != "script"

    def brought(self) -> Collection[str]:
        try:
            given = json.loads("".join(self._sources) or "{}")
        except ValueError, RecursionError:
            return ()
        return given if isinstance(given, dict) else ()


def _claim_number(name: str) -> int | None:
    found = _CLAIM.fullmatch(name)
    return int(found[1]) if found else None
