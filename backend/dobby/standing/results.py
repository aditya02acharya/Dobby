"""Whether a run found anything that the last one people heard about did not.

A model words the same findings differently each time, so comparing the text as a whole would
announce every run. Instead each sentence and each table row is looked for in the earlier result,
and recorded facts are compared by value. A figure, date or negation that differs always counts,
however alike the words are. When in doubt it is a change: hearing about nothing new is a smaller
mistake than missing something.
"""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import groupby

from rapidfuzz import fuzz, process

from dobby.contract import JobStatus
from dobby.evidence.figures import Figure, dates, figures
from dobby.evidence.guards import quote_warnings
from dobby.evidence.marks import without_markers
from dobby.evidence.normalise import normalise
from dobby.evidence.sentences import BlockKind, blocks, sentences, without_code

_ALIKE = 82  # of 100; below it two sentences are about different things
_CANDIDATES = 5  # the most similar passages that are read closely
_MOST_COMPARED = 500  # passages that are looked for in other words, which takes time
_SHOWN = 3
_LONGEST = 200
_LOOSE_POINT = re.compile(r"\s+(?=[.,;:!?](?:\s|$))")  # left behind by a citation marker


@dataclass(frozen=True)
class Result:
    """What one run found."""

    status: JobStatus
    day: date
    headline: str = ""
    facts: Mapping[str, str] = field(default_factory=dict)  # key: value with its unit
    texts: Sequence[str] = ()


def difference(before: Result, after: Result) -> str:
    """What is new, in a sentence or two. "" when nothing that matters changed."""
    if before.status != after.status:
        return f"This run ended {after.status}, the last one {before.status}. {after.headline}"
    found = [*_facts(before.facts, after.facts), *_passages(before, after)]
    if not found:
        return ""
    more = len(found) - _SHOWN
    text = " ".join(found[:_SHOWN])
    return f"{text} And {more} more." if more > 0 else text


def _facts(before: Mapping[str, str], after: Mapping[str, str]) -> Iterator[str]:
    """A value under another name is the same finding: each run names its facts itself."""
    if not before or not after:
        return  # one of the runs recorded none, which says nothing about the world
    for key, value in after.items():
        if key in before:
            if not _same_value(before[key], value):
                yield f"{key} went from {before[key]} to {value}."
        elif not any(_same_value(value, other) for other in before.values()):
            yield f"New: {key} is {value}."
    for key, value in before.items():
        if key not in after and not any(_same_value(value, other) for other in after.values()):
            yield f"{key} is no longer reported."


def _same_value(one: str, other: str) -> bool:
    """Also when an amount is written differently, as in “1,200 EUR” and “1200 euros”."""
    if normalise(one).text == normalise(other).text:
        return True
    ours, theirs = figures(one), figures(other)
    return (
        len(ours) == len(theirs) == 1
        and _is_amount(one, ours[0])
        and _is_amount(other, theirs[0])
        and ours[0].agrees(theirs[0])
        and ours[0].unit == theirs[0].unit
    )


def _is_amount(value: str, figure: Figure) -> bool:
    """Whether the value is this figure and nothing else."""
    return value.strip() == figure.text.strip()


@dataclass(frozen=True)
class _Passage:
    shown: str
    words: str  # without anything that only concerns the look


def _passages(before: Result, after: Result) -> Iterator[str]:
    old = [passage for text in before.texts for passage in _split(text, before.day)]
    new = [passage for text in after.texts for passage in _split(text, after.day)]
    yield from (f"New: “{_short(passage.shown)}”" for passage in _missing(new, old))
    yield from (f"Gone: “{_short(passage.shown)}”" for passage in _missing(old, new))


def _missing(passages: Sequence[_Passage], others: Sequence[_Passage]) -> Iterator[_Passage]:
    """The passages that say something no other passage says, in the same or in other words."""
    known = [other.words for other in others]
    exact = set(known)
    unmatched = [each for each in passages if each.words and each.words not in exact]
    for place, passage in enumerate(unmatched):
        if place >= _MOST_COMPARED or not _is_among(passage.words, known):
            yield passage


def _is_among(words: str, known: Sequence[str]) -> bool:
    alike = process.extract(
        words, known, scorer=fuzz.token_sort_ratio, score_cutoff=_ALIKE, limit=_CANDIDATES
    )
    return any(not quote_warnings(words, other) for other, _, _ in alike)


def _split(text: str, day: date) -> Iterator[_Passage]:
    """Sentences and table rows. Headings are left out, because they claim nothing."""
    text = _undated(without_markers(without_code(text)), day)
    for (table, row), group in groupby(blocks(text), key=lambda block: (block.table, block.row)):
        if table >= 0:
            cells = [text[cell.start : cell.end] for cell in group]
            if row > 0:
                yield _passage(" | ".join(cells))
            continue
        for block in group:
            if block.kind != BlockKind.HEADING:
                for start, end in sentences(text, block.start, block.end):
                    yield _passage(text[start:end])


def _passage(text: str) -> _Passage:
    shown = _LOOSE_POINT.sub("", " ".join(text.split()))
    return _Passage(shown, normalise(shown).text.strip(" .,;:"))


def _undated(text: str, day: date) -> str:
    """ "As of today" is the same finding whichever day today was."""
    written = {
        moment.text
        for moment in dates(text)
        if any(_is_around(reading, day) for reading in moment.readings)
    }
    for words in sorted(written, key=len, reverse=True):
        text = text.replace(words, "today")
    return text


def _is_around(reading: tuple[int, int, int], day: date) -> bool:
    near = (day + timedelta(days=offset) for offset in (-1, 0, 1))  # wherever the writer was
    return any(reading == (other.year, other.month, other.day) for other in near)


def _short(passage: str) -> str:
    return passage if len(passage) <= _LONGEST else passage[: _LONGEST - 1].rstrip() + "…"
