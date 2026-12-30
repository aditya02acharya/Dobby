"""Where the parts of a text start: pages, headings, sheets, rows and slides.

An outline is kept beside the text it describes, as `[{"start": 0, "label": "page 1"}, …]` in the
order of the text. Offsets count characters.
"""

import re
from bisect import bisect_right
from collections.abc import Iterable, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict

_NUMBERED = re.compile(r"(?:page|slide) (\d+)(?::.*)?", re.DOTALL)


class Section(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: int
    label: str


def read_outline(stored: Iterable[dict[str, Any]]) -> list[Section]:
    return [Section.model_validate(section) for section in stored]


def write_outline(sections: Iterable[Section]) -> list[dict[str, Any]]:
    return [section.model_dump() for section in sections]


def locate(sections: Sequence[Section], offset: int) -> str:
    """The label of the part that contains `offset`, or "" when the text has no parts there."""
    position = bisect_right(sections, offset, key=lambda section: section.start) - 1
    return sections[position].label if position >= 0 else ""


def span(sections: Sequence[Section], wanted: str, length: int) -> tuple[int, int] | None:
    """Where the part called `wanted` starts and ends. Its label may be given in part.

    An exact label wins over one that only contains the words, so "page 1" is not "page 12".
    """
    sought = wanted.strip().casefold()
    if not sought:
        return None
    labels = [section.label.casefold() for section in sections]
    position = next((i for i, label in enumerate(labels) if label == sought), None)
    if position is None:
        position = next((i for i, label in enumerate(labels) if sought in label), None)
    if position is None:
        return None
    after = position + 1
    end = sections[after].start if after < len(sections) else length
    return sections[position].start, end


def numbered(sections: Sequence[Section], length: int) -> dict[int, tuple[int, int]]:
    """Where each page or slide starts and ends, by its number. Empty for a text without any."""
    ends = [*(section.start for section in sections[1:]), length][: len(sections)]
    return {
        int(match[1]): (section.start, max(section.start, end))
        for section, end in zip(sections, ends, strict=True)
        if (match := _NUMBERED.fullmatch(section.label))
    }
