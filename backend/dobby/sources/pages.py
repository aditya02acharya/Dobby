"""Watching a web page for changes that matter."""

import asyncio
import re
from difflib import SequenceMatcher

from dobby.contract import EffectiveLimits
from dobby.core.errors import NotFound, Unavailable
from dobby.store.blobs import Blobs

from .extraction.dates import WRITTEN_DATE
from .extraction.extractor import Extractor
from .fetch import Fetcher
from .fetched import FetchOutcome

_SOME = "…"  # stands for what changes on every visit
# A page may hold lines of any length, made to keep these busy. So none may look far ahead from
# every place in a line.
_NOISE = [
    # "3 minutes ago", "just now"
    re.compile(
        r"\b(?:\d+|an?|a few|one)\s+"
        r"(?:sec(?:ond)?|min(?:ute)?|hour|hr|day|week|month|year)s?\s+ago\b"
        r"|\bjust now\b",
        re.IGNORECASE,
    ),
    # "Last updated: 3 November 2026", "Today is …": the date alone is not news
    re.compile(
        rf"(?<=\b)(?:last\s+)?(?:updated|modified|refreshed|checked|retrieved|today(?:\s+is)?|"
        rf"as of|current (?:date|time))\s*(?:on|at|:)?\s*(?:\w+day,?\s+)?(?:{WRITTEN_DATE})",
        re.IGNORECASE,
    ),
    # Times of day, with seconds, fractions and zone
    re.compile(
        r"\b\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:\s*(?:am|pm|utc|gmt|cet|cest|est|edt|pst|pdt)\b|z\b)?",
        re.IGNORECASE,
    ),
    # Counters
    re.compile(
        r"(?<![\d.,])\d[\d.,]* ?[km]? (?:views?|likes?|shares?|comments?|visitors?|followers?|"
        r"people (?:are )?(?:viewing|online|reading))\b",
        re.IGNORECASE,
    ),
    # Session keys and the like
    re.compile(r"\b(?=[a-f-]{0,40}\d)[0-9a-f]{8}[0-9a-f-]{8,2000}\b", re.IGNORECASE),
]
_MOST_LINES = 2000  # compared, between the first and the last difference
_MOST_CHANGES = 5  # told one by one
_LONGEST_QUOTE = 160


class PageUnavailable(Unavailable):
    """The page could not be read, so nothing is known about a change."""

    code = "page_unavailable"


class Pages:
    def __init__(self, fetcher: Fetcher, extractor: Extractor, blobs: Blobs) -> None:
        self._fetcher = fetcher
        self._extractor = extractor
        self._blobs = blobs

    async def fingerprint(self, url: str, *, limits: EffectiveLimits) -> str:
        """Equal as long as the page says the same, apart from clocks, counters and advertising.

        It names the stored text, so keep it in a column marked as `BlobRef`. Raises
        `PageUnavailable`, with the `outcome` in its detail, when the page could not be read.
        """
        fetched = await self._fetcher.get(url, limits=limits)
        if not fetched.ok:
            raise PageUnavailable(fetched.message, outcome=fetched.outcome)
        read = await self._extractor.extract_fetched(fetched)
        if not read.readable:
            raise PageUnavailable(read.note, outcome=FetchOutcome.UNSUPPORTED)
        return await self._blobs.put_text(await asyncio.to_thread(steady, read.text))

    async def changes(self, before: str, after: str) -> str:
        """What changed between two fingerprints, in a few sentences. "" when nothing did."""
        if before == after:
            return ""
        new = await self._blobs.get_text(after)
        try:
            old = await self._blobs.get_text(before)
        except NotFound:
            return "The page changed. What it said before is no longer stored."
        return await asyncio.to_thread(describe, old, new)


def steady(text: str) -> str:
    """The text without what differs between two visits to an unchanged page."""
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split())
        for noise in _NOISE:
            line = noise.sub(_SOME, line)
        line = " ".join(line.split())
        if line.strip(f"{_SOME} |-·"):
            lines.append(line)
    return "\n".join(lines)


def describe(old: str, new: str) -> str:
    before, after = _differing_middle(old.splitlines(), new.splitlines())
    if max(len(before), len(after)) > _MOST_LINES:
        return (
            f"The page changed in many places. It has {len(new.splitlines()):,} lines now and had "
            f"{len(old.splitlines()):,}."
        )
    changes: list[str] = []
    for kind, i1, i2, j1, j2 in SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        gone, come = before[i1:i2], after[j1:j2]
        paired = min(len(gone), len(come))
        changes += [_changed(a, b) for a, b in zip(gone, come, strict=False)]
        changes += [f"Gone: {_quote(line)}." for line in gone[paired:]]
        changes += [f"New: {_quote(line)}." for line in come[paired:]]
    more = len(changes) - _MOST_CHANGES
    ending = [f"There are {more} more changes." if more > 1 else "There is one more change."]
    return " ".join(changes[:_MOST_CHANGES] + (ending if more > 0 else []))


def _differing_middle(old: list[str], new: list[str]) -> tuple[list[str], list[str]]:
    """The lines from the first difference to the last, which is all that a comparison needs."""
    shorter = min(len(old), len(new))
    start = next((i for i in range(shorter) if old[i] != new[i]), shorter)
    room = shorter - start
    end = next((i for i in range(room) if old[-1 - i] != new[-1 - i]), room)
    return old[start : len(old) - end], new[start : len(new) - end]


def _changed(old: str, new: str) -> str:
    """Both versions, shortened around the words that differ."""
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    lead = max(0, start - _LONGEST_QUOTE // 3)
    if lead:
        lead = old.find(" ", lead, start) + 1 or lead
    return f"{_quote(old, lead)} became {_quote(new, lead)}."


def _quote(line: str, start: int = 0) -> str:
    shown = line[start : start + _LONGEST_QUOTE].strip()
    before = "… " if start else ""
    after = " …" if start + _LONGEST_QUOTE < len(line) else ""
    return f"“{before}{shown}{after}”"
