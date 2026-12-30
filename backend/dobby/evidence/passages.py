"""Turns a quote and the source it names into an evidence row."""

from collections.abc import Iterable
from dataclasses import dataclass

from dobby.contract import Located
from dobby.sources.outline import Section, read_outline
from dobby.sources.outline import locate as section_at
from dobby.store.tables import EvidenceRow, SourceRow

from .guards import differing_words, quote_warnings, surrounding_warnings
from .locate import LONGEST_NEAR, Match, SearchableText, closest, locate, locate_words

_CONTEXT = 200  # characters shown on each side of a passage
_FEW_WORDS = 4


@dataclass(frozen=True)
class OpenedSource:
    row: SourceRow
    text: SearchableText


def find_evidence(
    claim_id: str, quote: str, named: OpenedSource, others: Iterable[OpenedSource]
) -> EvidenceRow:
    """The passage in the source the agent named, or an honest account of not finding it.

    A quote that is in another source is reported and never moved there silently: the agent may
    have read the wrong thing. `others` is only read when it is needed.
    """
    match = locate(named.text, quote)
    if match.start is None or match.end is None:
        return EvidenceRow(
            claim_id=claim_id,
            source_id=named.row.id,
            quote=quote,
            located=Located.NOT_FOUND,
            warnings=[_why_not_found(quote, named, others)],
        )
    text = named.text.text
    passage = text[match.start : match.end]
    before, after = surroundings(text, match.start, match.end, _CONTEXT)
    return EvidenceRow(
        claim_id=claim_id,
        source_id=named.row.id,
        # The source's own words, so that nobody reads a passage that is not there.
        quote=passage,
        locator=_locator(read_outline(named.row.outline), match.start, match.end),
        start=match.start,
        end=match.end,
        before=before,
        after=after,
        located=match.located,
        warnings=_match_warnings(quote, passage, match, before, after),
    )


def surroundings(text: str, start: int, end: int, size: int) -> tuple[str, str]:
    """Text on each side, cut between words."""
    before, after = text[max(0, start - size) : start], text[end : end + size]
    if start > size and " " in before:
        before = before.split(" ", 1)[1]
    if end + size < len(text) and " " in after:
        after = after.rsplit(" ", 1)[0]
    return before, after


def _locator(outline: list[Section], start: int, end: int) -> str:
    first, last = section_at(outline, start), section_at(outline, end - 1)
    return f"{first} to {last}" if first and last and first != last else first or last


def _match_warnings(quote: str, passage: str, match: Match, before: str, after: str) -> list[str]:
    warnings = []
    if match.located is Located.NEAR:
        differences = differing_words(quote, passage)
        reading = f": the source reads {differences}" if differences else ""
        warnings.append(f"Not word for word ({match.score:.0%} alike){reading}.")
    if match.located is Located.NEAR or match.elided:
        warnings += quote_warnings(quote, passage, elided=match.elided)
    warnings += surrounding_warnings(before, passage, after)
    if match.occurrences > 1 and len(quote.split()) < _FEW_WORDS:
        warnings.append(
            f"These words occur {match.occurrences} times in the source and the first place was "
            "taken. A longer quote shows which one is meant."
        )
    return warnings


def _why_not_found(quote: str, named: OpenedSource, others: Iterable[OpenedSource]) -> str:
    number = named.row.number
    for other in others:
        if locate_words(other.text, quote):
            return (
                f"These words are in source {other.row.number} ({other.row.title}) and not in "
                f"source {number}."
            )
    if len(quote) > LONGEST_NEAR:
        return f"Not in source {number}. Quote only the sentences that matter, copied exactly."
    passage, _ = closest(named.text, quote)
    if passage:
        return f"Not in source {number}. The closest passage there reads: “{_short(passage)}”"
    return f"Nothing like these words is in source {number}."


def _short(text: str) -> str:
    words = " ".join(text.split())
    return words if len(words) <= 300 else f"{words[:300]}…"
