"""What a file says about itself when the job behind it is not complete.

Files travel without the page they were downloaded from. Someone who receives a partial result by
email has to be able to tell from the file alone.
"""

from dataclasses import dataclass
from typing import Any

from dobby.contract import JobStatus

from .markup import readable

_MOST_GAPS = 6


@dataclass(frozen=True)
class Label:
    short: str  # on every page
    explanation: str
    gaps: list[str]

    @property
    def lines(self) -> list[str]:
        return [f"{self.short}. {self.explanation}", *(f"•  {gap}" for gap in self.gaps)]


def label_for(status: JobStatus, gaps: list[dict[str, Any]]) -> Label | None:
    """None for complete work. `gaps` are those of the stored outcome (contract.Gap)."""
    listed = [readable(str(gap["text"])) for gap in gaps if gap.get("text")]
    if len(listed) > _MOST_GAPS:
        listed = [*listed[:_MOST_GAPS], f"and {len(listed) - _MOST_GAPS} more"]
    match status:
        case JobStatus.COMPLETE:
            return None
        case JobStatus.PARTIAL | JobStatus.BLOCKED:
            explanation = "Not every requirement was met or could be checked."
            return Label("Partial result", explanation + (" Open:" if listed else ""), listed)
        case JobStatus.CANCELLED:
            return Label("Unfinished", "The work was cancelled before it was checked.", [])
    return Label("Draft", "The work is still in progress and has not been checked in full.", [])
