"""What a writer works from: the text as a tree, its notes and how complete the work is."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from .label import Label
from .look import Pattern
from .notes import SourceNotes
from .tree import (
    Block,
    Heading,
)


@dataclass(frozen=True)
class Manuscript:
    title: str
    blocks: list[Block]
    notes: SourceNotes
    written_at: datetime
    label: Label | None = None
    pictures: Mapping[str, bytes] = field(default_factory=dict)  # by the name used in the text
    pattern: Pattern | None = None  # what it should look like, when somebody said so

    @property
    def heading_shift(self) -> int:
        """With a title of level 1, the sections below it (level 2) are the first level in Word."""
        levels = [block.level for block in self.blocks if isinstance(block, Heading)]
        starts_with_title = bool(self.blocks) and levels[:1] == [1] == [
            block.level for block in self.blocks[:1] if isinstance(block, Heading)
        ]
        return 1 if starts_with_title and 1 not in levels[1:] else 0
