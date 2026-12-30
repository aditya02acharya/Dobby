"""What a grader returns."""

from collections.abc import Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Grade:
    """`feedback` is written for whoever improves the prompt, so it says what was expected."""

    score: float  # 0 to 1
    passed: bool
    feedback: str = ""


@dataclass
class Marks:
    """Collects points for one answer. Each part counts equally."""

    points: list[float] = field(default_factory=list)
    faults: list[str] = field(default_factory=list)
    spoiled: bool = False

    def give(self, right: bool | float, fault: str) -> None:
        self.points.append(float(right))
        if right < 1:
            self.faults.append(fault)

    def share(self, missing: Iterable[str], total: int, what: str) -> None:
        """Points for a list of things of which some are missing."""
        absent = list(missing)
        if total:
            self.give(1 - len(absent) / total, f"{what}: {', '.join(absent)}")

    def spoil(self, fault: str) -> None:
        """A mistake that no other merit makes up for."""
        self.spoiled = True
        self.faults.append(fault)

    def grade(self, *, pass_at: float = 1.0) -> Grade:
        score = 0.0 if self.spoiled or not self.points else sum(self.points) / len(self.points)
        return Grade(score, not self.spoiled and score >= pass_at, " ".join(self.faults))
