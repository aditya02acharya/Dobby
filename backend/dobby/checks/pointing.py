"""Whether the place a reviewer points to exists.

A reviewer that cannot show what it means has not shown anything. Code looks up every place, in the
text the reviewer was given.
"""

import re

from dobby.contract import Located
from dobby.evidence.locate import SearchableText, locate

from .vouching import REMOVED

_MARKS = re.compile(r"\[\^c\d+\]|[*_`#|>]+")
_PLACE = re.compile(
    r"(?:(?:page|slide|sheet|section|line|row|figure|table|chart)\s+[\w.]+|[^!\n]{1,40}![A-Z]{1,3}\d+)",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d+")
_FEWEST = 8  # letters and digits; less could be anywhere
_FEWEST_DIGITS = 3
_WRITTEN_HERE = re.compile(rf"{re.escape(REMOVED)}|^=== File: .* ===$", re.MULTILINE)

_HIDDEN = re.compile(r"\[hidden (?:\d+|in line \d+)\]")  # what a model reads in place of a secret


class Shown:
    """The material as the reviewer saw it."""

    def __init__(self, text: str) -> None:
        text = _WRITTEN_HERE.sub("", text)  # code put it there, so it proves nothing
        self.text = text
        self._plain = SearchableText(_plain(text))
        self._raw = SearchableText(text)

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
        if _PLACE.fullmatch(pointer):
            named = rf"(?<!\w){re.escape(pointer)}(?!\w)"  # slide 1 is not slide 12
            return re.search(named, self.text, re.IGNORECASE) is not None
        if letters < _FEWEST and letters < sum(c.isalnum() for c in self.text) / 2:
            return self._is_the_one_figure(pointer)
        return stands_in(self._raw, pointer) or stands_in(self._plain, _plain(pointer))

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


def _plain(text: str) -> str:
    """Without citation markers and Markdown, which reviewers tend to leave out."""
    return _MARKS.sub("", text)
