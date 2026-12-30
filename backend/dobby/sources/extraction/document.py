"""What reading a file or page gives."""

from datetime import datetime
from typing import Annotated, Self

from pydantic import AfterValidator, BaseModel, ConfigDict

from dobby.sources.outline import Section

from .writer import tidy

_LONGEST_LINE = 300  # characters
_MOST_SECTIONS = 5000


def _shortened(text: str) -> str:
    line = tidy(text)
    return line if len(line) <= _LONGEST_LINE else f"{line[: _LONGEST_LINE - 1]}…"


type Line = Annotated[str, AfterValidator(_shortened)]
"""What a file says about itself. It is shown and stored everywhere, whatever a stranger put in."""

type Outline = Annotated[list[Section], AfterValidator(lambda parts: parts[:_MOST_SECTIONS])]


class Link(BaseModel):
    model_config = ConfigDict(frozen=True)

    text: str
    url: str


class Extracted(BaseModel):
    """`readable` is False when there is no text to work with; `note` then says why.

    `note` may also be set for a readable file, to say what is missing from the text.
    """

    model_config = ConfigDict(frozen=True)

    text: str = ""
    outline: Outline = []
    title: Line = ""
    author: Line = ""
    publisher: Line = ""
    published_at: datetime | None = None  # None: not stated. Never guessed.
    updated_at: datetime | None = None  # of a web page; None: not stated
    version: Line = ""  # e.g. "Updated 5 November 2026"
    links: list[Link] = []  # places a web page leads to
    readable: bool = True
    note: str = ""

    @classmethod
    def unreadable(cls, note: str) -> Self:
        return cls(readable=False, note=note)
