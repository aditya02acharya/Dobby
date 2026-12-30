"""What reading a file or page gives."""

from datetime import datetime
from typing import Annotated, Self

from pydantic import AfterValidator, Base64Bytes, BaseModel, ConfigDict

from dobby.contract import Missing, Receipt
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


class Attachment(BaseModel):
    """A file that came inside another one."""

    model_config = ConfigDict(frozen=True)

    name: str
    data: Base64Bytes


class Extracted(BaseModel):
    """`readable` is False when there is no text to work with; `note` then says why.

    `receipt` says what the file is, and what is missing from the text also of a readable one.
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
    receipt: Receipt = Receipt()
    remark: str = ""  # why it has no text, when nothing is wrong with that, as with a picture
    refused: bool = False  # it must not be kept at all
    attachments: list[Attachment] = []

    @property
    def note(self) -> str:
        return " ".join(filter(None, [self.remark, *(each.text for each in self.receipt.missing)]))

    @classmethod
    def unreadable(
        cls, reason: str, *, act: str = "", what: str = "", unit: str = "", total: int = 0
    ) -> Self:
        """The rest is as in `contract.Missing` and `contract.Receipt`."""
        missing = [Missing(text=reason, act=act)]
        receipt = Receipt(what=what, unit=unit, total=total, missing=missing)
        return cls(readable=False, receipt=receipt)


def lacking(*reasons: str) -> list[Missing]:
    """What a reader could not read, without those that are empty."""
    return [Missing(text=reason) for reason in reasons if reason]
