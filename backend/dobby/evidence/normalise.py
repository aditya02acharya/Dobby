"""Text reduced to what a careful reader would call the same words, with a way back.

Extracted text and copied quotes differ in ways that change nothing: typographic quotes, line
breaks, hyphenation at the end of a line, capitals, emphasis marks. `normalise` removes those and
remembers which characters of the original each result came from.
"""

import re
import unicodedata
from array import array
from dataclasses import dataclass
from functools import lru_cache

_DROPPED = "\u00ad\u200b\u200c\u200d\u2060\ufeff"
_HYPHENS = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_MARKS = "\u0300-\u036f"
_TOKEN = re.compile(
    rf"""
    (?P<plain>[a-z0-9]+(?![{_MARKS}]))
  | (?P<space>[\s\u00a0\u202f\u2009|]+)
  | (?P<dropped>[{_DROPPED}]+)
  | (?P<hyphen>[{_HYPHENS}]+)
  | (?P<link>\]\([^()\s]*\))
  | (?P<bracket>[\[\]]+)
  | (?P<emphasis>[*_`\#]+)
  | (?P<ellipsis>\u2026)
  | (?P<cluster>.[{_MARKS}]+)
  | (?P<other>.)
    """,
    re.VERBOSE | re.DOTALL,
)
_QUOTES = {ord(mark): "'" for mark in "‘’‚‛′´"} | {ord(mark): '"' for mark in "“”„‟«»″"}


@dataclass(frozen=True)
class Normalised:
    text: str
    starts: array[int]  # where in the original each character begins
    ends: array[int]  # and ends

    def original_span(self, start: int, end: int) -> tuple[int, int]:
        return self.starts[start], self.ends[end - 1]


class _Builder:
    def __init__(self) -> None:
        self.parts: list[str] = []
        self.starts: array[int] = array("I")
        self.ends: array[int] = array("I")

    def add(self, text: str, start: int, end: int) -> None:
        """Every character of `text` stands for the whole of `start:end`."""
        self.parts.append(text)
        self.starts.extend([start] * len(text))
        self.ends.extend([end] * len(text))

    def copy(self, text: str, start: int) -> None:
        """`text` stands for as many characters of the original."""
        self.parts.append(text)
        self.starts.extend(range(start, start + len(text)))
        self.ends.extend(range(start + 1, start + len(text) + 1))

    def space(self, start: int, end: int) -> None:
        if self.parts and not self.parts[-1].endswith(" "):
            self.add(" ", start, end)


def normalise(text: str) -> Normalised:
    built = _Builder()
    position = 0
    while match := _TOKEN.match(text, position):
        kind, piece, start, position = match.lastgroup, match.group(), match.start(), match.end()
        match kind:
            case "plain":
                built.copy(piece, start)
            case "space":
                built.space(start, position)
            case "hyphen":
                position = _hyphen(built, text, start, position)
            case "ellipsis":
                built.add("...", start, position)
            case "emphasis" if _inside_word(text, start, position):
                built.copy(piece, start)
            case "cluster" | "other":
                built.add(_folded(piece), start, position)
            case _:
                pass  # dropped characters, brackets, link targets, emphasis
    return Normalised("".join(built.parts), built.starts, built.ends)


@lru_cache(maxsize=4096)
def _folded(piece: str) -> str:
    return unicodedata.normalize("NFKC", piece.translate(_QUOTES)).casefold()


def _inside_word(text: str, start: int, end: int) -> bool:
    """`3*4` and `snake_case` keep their marks; `**bold**` does not."""
    return text[start - 1 : start].isalnum() and text[end : end + 1].isalnum()


def _hyphen(built: _Builder, text: str, start: int, end: int) -> int:
    """Join words that a hyphen or a line break splits, keep minus signs, and drop dashes.

    Whether "well-\\nknown" was "well-known" or "wellknown" cannot be told, so every hyphen
    between letters goes, in the source and in the quote alike.
    """
    before = text[start - 1 : start]
    line_break = re.compile(r"[ \t]*\r?\n[ \t]*").match(text, end)
    resume = line_break.end() if line_break else end
    after = text[resume : resume + 1]
    if before.isalpha() and after.isalpha():
        return resume
    if after.isdigit():  # a minus sign, a range or a name such as COVID-19
        built.add("-", start, end)
        return resume if before.isalnum() else end
    built.space(start, end)
    return end
