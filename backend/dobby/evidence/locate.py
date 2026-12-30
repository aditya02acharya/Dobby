"""Finds a quote in the stored text of a source, and says how good the match is.

Exact first, then the same words in a different typography, then a near match with its score. A
near match is never proof on its own: `guards` compares what the two passages actually say.
"""

import re
from bisect import bisect_left
from dataclasses import dataclass
from functools import cached_property

from rapidfuzz import fuzz

from dobby.contract import Located

from .normalise import Normalised, normalise

NEAR = 0.85  # faithful quotes score above this; unrelated text stays below 0.5
_SHORTEST_NEAR = 20  # characters; anything shorter resembles something by chance
LONGEST_NEAR = 2_000  # a longer quote is copied exactly or not at all
_STRETCH = 50_000  # characters compared in one go, during which no other thread runs
_LARGEST_GAP = 1500  # characters that "…" may leave out
_ELLIPSIS = re.compile(r"\s*[\[(]?(?:\u2026|\.{3,})[\])]?\s*")
_OUTER_QUOTES = "\"'“”„‟«»‘’ \t\r\n"


@dataclass(frozen=True)
class Match:
    located: Located
    start: int | None = None  # offsets into the source text
    end: int | None = None
    score: float = 0.0  # 1 for the same words, otherwise how alike they are
    occurrences: int = 0  # places with exactly these words
    elided: bool = False  # the quote leaves something out with "…"

    @property
    def found(self) -> bool:
        return self.located is not Located.NOT_FOUND


NOT_FOUND = Match(Located.NOT_FOUND)


class SearchableText:
    """The text of one source, prepared once for any number of quotes."""

    def __init__(self, text: str) -> None:
        self.text = text

    @cached_property
    def normalised(self) -> Normalised:
        return normalise(self.text)


def locate(source: SearchableText, quote: str) -> Match:
    if exact := locate_words(source, quote):
        return exact
    quote = quote.strip()
    if not any(character.isalnum() for character in quote):
        return NOT_FOUND
    elided = _locate_elided(source, quote)
    return elided if elided.found else _locate_near(source, quote, 0, len(source.text))


def locate_words(source: SearchableText, quote: str) -> Match | None:
    """Only where the source has these very words, which is quick to find out."""
    quote = quote.strip()
    if not any(character.isalnum() for character in quote):
        return None
    return _locate_same(source, quote, 0, len(source.text))


def closest(source: SearchableText, quote: str) -> tuple[str, float]:
    """The passage most like `quote`, however unlike, so that a wrong quote can be put right."""
    match = _near(source, normalise(quote).text, 0, len(source.normalised.text), cutoff=0.6)
    if match.start is None or match.end is None:
        return "", 0.0
    return source.text[match.start : match.end], match.score


def _locate_same(source: SearchableText, quote: str, first: int, last: int) -> Match | None:
    """`first` and `last` limit the search to a part of the original text."""
    for wanted in dict.fromkeys((quote, quote.strip(_OUTER_QUOTES))):
        spans = places(source.text, wanted, first, last)
        if spans:
            return Match(Located.EXACT, *spans[0], score=1.0, occurrences=len(spans))
    folded = source.normalised
    spans = places(folded.text, _folded_quote(quote), *_folded_range(folded, first, last))
    if spans:
        start, end = folded.original_span(*spans[0])
        return Match(Located.NORMALISED, start, end, score=1.0, occurrences=len(spans))
    return None


def _locate_near(source: SearchableText, quote: str, first: int, last: int) -> Match:
    low, high = _folded_range(source.normalised, first, last)
    return _near(source, _folded_quote(quote), low, high, cutoff=NEAR)


def _folded_quote(quote: str) -> str:
    return normalise(quote.strip(_OUTER_QUOTES)).text.strip()


def _locate_elided(source: SearchableText, quote: str) -> Match:
    pieces = [piece for piece in _ELLIPSIS.split(quote.strip(_OUTER_QUOTES)) if piece]
    if len(pieces) < 2 or any(len(piece.split()) < 2 for piece in pieces):
        return NOT_FOUND
    matches: list[Match] = []
    first, last = 0, len(source.text)
    for piece in pieces:
        match = _locate_same(source, piece, first, last) or _locate_near(source, piece, first, last)
        if match.end is None:
            return NOT_FOUND
        matches.append(match)
        first, last = match.end, min(match.end + _LARGEST_GAP, len(source.text))
    near = any(match.located is Located.NEAR for match in matches)
    return Match(
        Located.NEAR if near else Located.NORMALISED,
        matches[0].start,
        matches[-1].end,
        score=min(match.score for match in matches),
        occurrences=matches[0].occurrences,
        elided=True,
    )


def _folded_range(folded: Normalised, first: int, last: int) -> tuple[int, int]:
    """The normalised offsets that stand for `first:last` of the original."""
    return bisect_left(folded.starts, first), bisect_left(folded.starts, last)


def places(
    text: str, wanted: str, first: int = 0, last: int | None = None
) -> list[tuple[int, int]]:
    """Every place where `wanted` stands on its own: "104" is not found in "1,104" or "1045"."""
    if not wanted:
        return []
    spans = []
    start = text.find(wanted, first, last)
    while start != -1:
        end = start + len(wanted)
        if not (_continues(text, start, -1) or _continues(text, end - 1, 1)):
            spans.append((start, end))
        start = text.find(wanted, start + 1, last)
    return spans


def _continues(text: str, edge: int, step: int) -> bool:
    """Whether the word or number at `edge` goes on outside the match."""
    inner = text[edge]
    if not _spaced(inner):
        return False
    position = edge + step
    if not 0 <= position < len(text):
        return False
    outer = text[position]
    if _spaced(outer):
        return True
    beyond = position + step
    return inner.isdigit() and outer in ".," and 0 <= beyond < len(text) and text[beyond].isdigit()


def _spaced(character: str) -> bool:
    """Part of a word in a script that puts spaces between words, as Chinese does not."""
    return character.isalnum() and ord(character) <= 0x2E80


def _near(source: SearchableText, wanted: str, low: int, high: int, *, cutoff: float) -> Match:
    if not _SHORTEST_NEAR <= len(wanted) <= LONGEST_NEAR:
        return NOT_FOUND
    folded = source.normalised
    if high - low < len(wanted) * cutoff:
        return NOT_FOUND  # `partial_ratio` would find the source inside the quote
    span = _most_alike(folded.text, wanted, low, high, cutoff)
    if span is None:
        return NOT_FOUND
    start, end = _whole_words(folded.text, *span)
    # Scored again on whole words, so that the score describes the passage that is shown.
    score = fuzz.ratio(wanted, folded.text[start:end]) / 100
    if score < cutoff:
        return NOT_FOUND
    return Match(Located.NEAR, *folded.original_span(start, end), score=score)


def _most_alike(
    text: str, wanted: str, low: int, high: int, cutoff: float
) -> tuple[int, int] | None:
    """Stretch by stretch, because one comparison stops everything else in the process."""
    best, span = cutoff * 100, None
    for start in range(low, high, _STRETCH):
        # Each stretch goes on into the next, so that a passage across the border is seen whole.
        stretch = text[start : min(high, start + _STRETCH + 2 * len(wanted))]
        if start > low and len(stretch) <= 2 * len(wanted):
            break  # all of it was in the stretch before
        found = fuzz.partial_ratio_alignment(wanted, stretch, score_cutoff=best)
        if found is None or found.dest_end <= found.dest_start:
            continue
        if span is None or found.score > best:
            best, span = found.score, (start + found.dest_start, start + found.dest_end)
    return span


def _whole_words(text: str, start: int, end: int) -> tuple[int, int]:
    while start > 0 and text[start].isalnum() and text[start - 1].isalnum():
        start -= 1
    while end < len(text) and text[end - 1].isalnum() and text[end].isalnum():
        end += 1
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end
