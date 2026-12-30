"""Collects text and remembers where its parts start."""

import math
import re
import time

from dobby.sources.outline import Section

LONGEST_TEXT = 5_000_000  # characters: about 2,000 pages
_SPACES = re.compile(r"\s+")
# Control characters and halves of characters too, which the database refuses.
_INVISIBLE = re.compile(
    r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff"
    r"\ud800-\udfff]"
)


class TextFull(Exception):
    """There is more than we keep, or have time for. What was written so far stays."""


class Writer:
    def __init__(self, until: float = math.inf) -> None:
        """`until` is when to stop, in processor seconds of this process."""
        self._until = until
        self._parts: list[str] = []
        self._length = 0
        self.sections: list[Section] = []

    @property
    def text(self) -> str:
        return "".join(self._parts).rstrip()

    @property
    def length(self) -> int:
        return self._length

    def section(self, label: str) -> None:
        """What is written next belongs to a new part."""
        self.sections.append(Section(start=self._length, label=tidy(label)[:200]))

    def line(self, text: str) -> None:
        self._add(text + "\n")

    def paragraph(self, text: str) -> None:
        if text:
            self._add(text + "\n\n")

    def heading(self, text: str, level: int = 1) -> None:
        if text:
            self.section(text)
            self.paragraph(f"{'#' * level} {text}")

    @property
    def is_late(self) -> bool:
        """Whether a reader should stop, for one that has nothing to write at the moment."""
        return time.process_time() > self._until

    def _add(self, text: str) -> None:
        room = LONGEST_TEXT - self._length
        self._parts.append(text[:room])
        self._length += min(len(text), room)
        if len(text) > room or self.is_late:
            raise TextFull


def tidy(text: str) -> str:
    """One line with single spaces, and without characters nobody can see.

    Invisible characters break quotations, and are a way to hide instructions from the reader.
    """
    return _SPACES.sub(" ", _INVISIBLE.sub("", text)).strip()


def row(cells: list[str]) -> str:
    return " | ".join(cells)
