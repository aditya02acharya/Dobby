"""Whether the place a reviewer points to exists.

A reviewer that cannot show what it means has not shown anything. Code looks up every place, in the
text and among the pictures that the reviewer was given. What is in a picture it cannot look up: of
such a place it only knows that the picture is there.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from dobby.contract import Located
from dobby.evidence.locate import SearchableText, locate

from .headings import PUT_IN
from .vouching import REMOVED

_MARKS = re.compile(r"\[\^c\d+\]|[*_`#|>]+")
_PLACE = re.compile(
    r"(?:(?:page|slide|sheet|section|line|row|figure|table|chart)\s+[\w.]+|[^!\n]{1,40}![A-Z]{1,3}\d+)",
    re.IGNORECASE,
)
_PART_OF_A_PAGE = re.compile(  # “page 2, the legend”
    r"(?P<what>page|slide|picture)\s+(?P<number>\d{1,4})\s*[,:;(–—-]\s*(?P<part>\S.*)",
    re.IGNORECASE | re.DOTALL,
)
_NUMBER = re.compile(r"\d+")
_FEWEST = 8  # letters and digits; less could be anywhere
_FEWEST_DIGITS = 3
_HIDDEN = re.compile(r"\[hidden (?:\d+|in line \d+)\]")  # what a model reads in place of a secret


@dataclass(frozen=True)
class Pointer:
    """Where a reviewer says that something is: in words, or in an attached picture."""

    words: str
    picture: int = 0  # its number; 0: in none
    part: str = ""  # of the picture

    def __str__(self) -> str:
        shown = f"picture {self.picture}, {self.part or 'no part named'}" if self.picture else ""
        return self.words or shown or "(nothing was quoted)"


class Shown:
    """The material as the reviewer saw it. `pages` says of which page each picture is."""

    def __init__(self, text: str, pages: Sequence[int] = ()) -> None:
        self.pages = pages
        text = PUT_IN.sub("", text).replace(REMOVED, "")  # code put it there, so it proves nothing
        self.text = text
        self._plain = SearchableText(_plain(text))
        self._raw = SearchableText(text)

    def shows(self, pointer: Pointer) -> bool:
        """Whether this place exists, in the words or as a named part of a picture."""
        return self.picture_of(pointer) > 0 or self.has(pointer.words)

    def picture_of(self, pointer: Pointer) -> int:
        """The number of the picture that it points to, or 0. A picture as a whole is no place."""
        number, part = pointer.picture, pointer.part
        if number == 0 and (found := _PART_OF_A_PAGE.fullmatch(pointer.words.strip())):
            number, part = int(found["number"]), found["part"]
            if found["what"].lower() != "picture":
                number = self.pages.index(number) + 1 if number in self.pages else 0
        return number if 1 <= number <= len(self.pages) and part.strip() else 0

    def has(self, pointer: str) -> bool:
        """Whether these words, or this named place such as “slide 3” or “Costs!B4”, are there."""
        pointer = pointer.strip().strip("\"'“”‘’").strip()
        if _HIDDEN.search(pointer):  # the value itself stands here, so what is around it counts
            around = [each.strip() for each in _HIDDEN.split(pointer)]
            enough = sum(character.isalnum() for character in "".join(around)) >= _FEWEST
            return enough and all(
                each in self.text or stands_in(self._raw, each) for each in around if each
            )
        letters = sum(character.isalnum() for character in pointer)
        if letters == 0:
            return False
        if self._is_attached(pointer):
            return True
        if _PLACE.fullmatch(pointer):
            named = rf"(?<!\w){re.escape(pointer)}(?!\w)"  # slide 1 is not slide 12
            return re.search(named, self.text, re.IGNORECASE) is not None
        if letters < _FEWEST and letters < sum(c.isalnum() for c in self.text) / 2:
            return self._is_the_one_figure(pointer)
        return stands_in(self._raw, pointer) or stands_in(self._plain, _plain(pointer))

    def _is_attached(self, pointer: str) -> bool:
        """Whether it names a page that was attached, such as “slide 3”."""
        named = re.fullmatch(r"(?:page|slide)\s+(\d{1,4})", pointer, re.IGNORECASE)
        return named is not None and int(named[1]) in self.pages

    def _is_the_one_figure(self, pointer: str) -> bool:
        """A figure such as “8.380 €” in a table is short, and yet it names one place."""
        if sum(character.isdigit() for character in pointer) < _FEWEST_DIGITS:
            return False
        alone = rf"(?<![\w.,]){re.escape(pointer)}(?!\w|[.,]\d)"
        return len(re.findall(alone, self.text)) == 1


def stands_in(text: SearchableText, pointer: str) -> bool:
    """A word may differ, because models copy imperfectly. A number may not."""
    match = locate(text, pointer)
    if match.located is not Located.NEAR:
        return match.found
    passage = text.text[match.start : match.end]
    return set(_NUMBER.findall(pointer)) <= set(_NUMBER.findall(passage))


class Places:
    """The text of a file, read once for any number of places in it."""

    def __init__(self, text: str) -> None:
        self.text = text
        self._raw = SearchableText(text)

    @cached_property
    def _unmarked(self) -> tuple[list[int], SearchableText]:
        kept = _without_marks(self.text)
        return kept, SearchableText("".join(self.text[at] for at in kept))

    def find(self, pointer: str) -> tuple[int, int] | None:
        """From where to where these words stand. None if they do not."""
        pointer = pointer.strip().strip("\"'“”‘’").strip()
        if (found := locate(self._raw, pointer)).start is not None and found.end:
            return found.start, found.end
        kept, plain = self._unmarked
        found = locate(plain, _plain(pointer))
        if found.start is None or not found.end:
            return None
        return kept[found.start], kept[found.end - 1] + 1


def place_in(text: str, pointer: str) -> tuple[int, int] | None:
    return Places(text).find(pointer)


def lines_between(text: str, start: int, end: int) -> dict[str, int]:
    """The numbers of the first and the last line there, as in a `Spot`."""
    first = text.count("\n", 0, start) + 1
    return {"start": first, "end": first + text[start:end].rstrip("\n").count("\n")}


def _without_marks(text: str) -> list[int]:
    """The places of the characters that `_plain` keeps."""
    kept, start = [], 0
    for mark in _MARKS.finditer(text):
        kept += range(start, mark.start())
        start = mark.end()
    return [*kept, *range(start, len(text))]


def _plain(text: str) -> str:
    """Without citation markers and Markdown, which reviewers tend to leave out."""
    return _MARKS.sub("", text)
