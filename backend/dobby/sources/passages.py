"""Finding words in a text, and cutting pieces out of it."""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import accumulate

from .outline import Section, locate

_AROUND = 200  # characters shown on each side
_UNBROKEN = re.compile(r"\S+")
_WORD = re.compile(r"\w+")
_LINE = re.compile(r"[^\n]+")
_BREAK_WITHIN = 300  # a piece may end this much earlier, to end between lines or words

# Written one way in the source and another by whoever looks for them.
_PLAIN = str.maketrans(
    dict.fromkeys("’‘\u02bc`", "'")
    | dict.fromkeys("“”„«»", '"')
    | dict.fromkeys("\u2010\u2011–—−", "-")
)


@dataclass(frozen=True)
class Passage:
    start: int
    end: int
    text: str
    before: str
    after: str
    section: str
    exact: bool = True  # False: the line holds most of the words, though not in this order


def find(text: str, sections: Sequence[Section], wanted: str, limit: int) -> list[Passage]:
    """Where `wanted` occurs, whatever the case, spacing and kind of quotation mark.

    When it does not, the lines that hold most of its words.
    """
    words = _plain(wanted).split()
    if not words:
        return []
    places = _places(text, " ".join(words), limit)
    exact = bool(places)
    if not places:
        places = _closest_lines(text, wanted, limit)
    return [_passage(text, sections, start, end, exact=exact) for start, end in places]


def _plain(text: str) -> str:
    """The same length as `text`, so that offsets into one hold for the other."""
    plain = text.translate(_PLAIN)
    lower = plain.lower()
    if len(lower) == len(plain):
        return lower
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in plain)  # as for "İ"


def _places(text: str, wanted: str, limit: int) -> list[tuple[int, int]]:
    """Looks in the text with single spaces, and finds the way back to the original.

    A regular expression would do in one line, but takes hours on a text made for that.
    """
    text = _plain(text)
    words = text.split()
    starts = [word.start() for word in _UNBROKEN.finditer(text)]
    new_starts = list(accumulate((len(word) + 1 for word in words), initial=0))
    single_spaced = " ".join(words)

    def original(position: int) -> int:
        index = bisect_right(new_starts, position) - 1
        return starts[index] + position - new_starts[index]

    places: list[tuple[int, int]] = []
    position = single_spaced.find(wanted)
    while position >= 0 and len(places) < limit:
        end = position + len(wanted)
        places.append((original(position), original(end - 1) + 1))
        position = single_spaced.find(wanted, end)
    return places


def _closest_lines(text: str, wanted: str, limit: int) -> list[tuple[int, int]]:
    sought = {word for word in _WORD.findall(wanted.lower()) if len(word) > 2 or word.isdecimal()}
    if len(sought) < 2:
        return []
    scored = [
        (score, span) for score, span in _score_lines(text, sought) if score * 3 >= len(sought) * 2
    ]
    best = sorted(scored, key=lambda entry: (-entry[0], entry[1]))[:limit]
    return sorted(span for _, span in best)


def _score_lines(text: str, sought: set[str]) -> Iterator[tuple[int, tuple[int, int]]]:
    for line in _LINE.finditer(text):
        yield len(sought.intersection(_WORD.findall(line[0].lower()))), line.span()


def _passage(
    text: str, sections: Sequence[Section], start: int, end: int, *, exact: bool
) -> Passage:
    before = text[max(0, start - _AROUND) : start]
    after = text[end : end + _AROUND]
    if start > _AROUND:
        before = before.partition(" ")[2] or before
    if end + _AROUND < len(text):
        after = after.rpartition(" ")[0] or after
    return Passage(start, end, text[start:end], before, after, locate(sections, start), exact)


def line_starts(text: str) -> list[int]:
    """Where each line begins. What a last line break ends is not followed by another line."""
    starts = [0, *(match.end() for match in re.finditer("\n", text))]
    return starts[:-1] if len(starts) > 1 and starts[-1] == len(text) else starts


def cut(text: str, start: int, end: int, length: int) -> int:
    """Where a piece of at most `length` characters from `start` should end, up to `end`."""
    if start + length >= end:
        return end
    furthest = start + length
    earliest = max(start + 1, furthest - _BREAK_WITHIN)
    for gap in ("\n", " "):
        position = text.rfind(gap, earliest, furthest)
        if position >= 0:
            return position + 1
    return furthest
