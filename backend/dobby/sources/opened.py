"""What goes into the library of a job's sources, and what comes out of it."""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from dobby.contract import Source, SourceKind

from .extraction.document import Link
from .fetched import FetchOutcome
from .outline import Section


@dataclass(frozen=True, kw_only=True)
class NewSource:
    """Something that was read. `sha256` is of the original bytes; "" means the text itself.

    Of a web page only the text and this hash are kept, not the original.
    """

    kind: SourceKind
    title: str
    text: str
    outline: Sequence[Section] = ()
    author: str = ""
    publisher: str = ""
    published_at: datetime | None = None
    version: str = ""
    url: str | None = None
    asked: str = ""  # of a tool's answer: a digest of the question
    file_id: str | None = None
    member: str = ""  # path inside a project
    sha256: str = ""
    private: bool = False


@dataclass(frozen=True)
class Opened:
    """`source` is None when nothing was added, and `message` says why.

    With a source, `message` is what a reader should know about it, such as pages that are missing.
    """

    source: Source | None
    outcome: FetchOutcome = FetchOutcome.OK
    message: str = ""
    new: bool = False  # False: the job had already read exactly this
    links: Sequence[Link] = field(default_factory=tuple)


@dataclass(frozen=True)
class Slice:
    source: Source
    text: str
    start: int
    end: int
    section: str  # the part that `start` is in
    sections: list[str]  # every part, for choosing the next one

    @property
    def more(self) -> bool:
        return self.end < self.source.size_chars

    def shortened(self, most: int) -> Slice:
        """At most `most` characters of it, up to the end of a line where there is one."""
        if len(self.text) <= most:
            return self
        end = self.text.rfind("\n", 0, most) + 1 or most
        return replace(self, text=self.text[:end], end=self.start + end)
