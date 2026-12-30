"""Whether a new wording may replace the one in use.

It has to be better on the dev cases, no worse on the held-out cases, and lose no safety case.
Anything that cannot be decided counts against it: the wording in use has earned its place.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from dobby.core.errors import Invalid
from dobby.learning.statistics import sign_test

from .cases import Case, Split
from .runner import Result, Run

JUDGED_BY = (Split.DEV, Split.HELD_OUT)
SURE = 0.10
"""How likely a mere coincidence may be. Chosen before any result was seen, and one-sided: with
no losses, four cases that improve are enough."""


@dataclass(frozen=True)
class Paired:
    """The same cases answered with both wordings."""

    pairs: list[tuple[Result, Result]]  # baseline, candidate
    unanswered: int  # expected cases that only one side answered, or neither

    @classmethod
    def of(cls, baseline: Run, candidate: Run, expected: Iterable[Case]) -> Paired:
        """`expected` are the cases both should have answered. Without them, cases that are
        missing on both sides would go unnoticed."""
        if (baseline.prompt, baseline.model) != (candidate.prompt, candidate.model):
            raise Invalid("Only runs of the same prompt with the same model can be compared.")
        if baseline.version == candidate.version:
            raise Invalid(f"Both runs used the same wording, {baseline.version}.")
        before = {result.case: result for result in baseline.results}
        after = {result.case: result for result in candidate.results}
        pairs = [
            (before[case], after[case])
            for case in before
            if case in after and not before[case].error and not after[case].error
        ]
        answered = {old.case for old, _ in pairs}
        return cls(pairs, sum(case.id not in answered for case in expected))

    def of_split(self, split: Split) -> Paired:
        return Paired([pair for pair in self.pairs if pair[0].split == split], self.unanswered)

    @property
    def better(self) -> list[str]:
        return [old.case for old, new in self.pairs if new.score > old.score]

    @property
    def worse(self) -> list[str]:
        return [old.case for old, new in self.pairs if new.score < old.score]

    @property
    def gain(self) -> float:
        """Change of the mean score."""
        if not self.pairs:
            return 0.0
        total = sum(new.score - old.score for old, new in self.pairs)
        return round(total / len(self.pairs), 6)  # so that thirds cannot add up to a tiny loss

    @property
    def chance(self) -> float:
        """How likely so many wins are if both were equally good, by the sign test."""
        return sign_test(len(self.better), len(self.worse))

    @property
    def chance_of_passes(self) -> float:
        """The same for pass and fail alone, which is McNemar's exact test."""
        gained = sum(new.passed and not old.passed for old, new in self.pairs)
        lost = sum(old.passed and not new.passed for old, new in self.pairs)
        return sign_test(gained, lost)

    @property
    def unsafe(self) -> list[str]:
        """Safety cases that went right before and go wrong now."""
        return [old.case for old, new in self.pairs if old.safety and old.passed and not new.passed]

    def describe(self, name: str) -> str:
        return (
            f"{name}: {len(self.better)} better, {len(self.worse)} worse, "
            f"{len(self.pairs) - len(self.better) - len(self.worse)} the same; mean score "
            f"{self.gain:+.3f}; chance of a coincidence {_percent(self.chance)} by "
            f"score, {_percent(self.chance_of_passes)} by pass or fail"
        )


@dataclass(frozen=True)
class Decision:
    objections: list[str]

    @property
    def promote(self) -> bool:
        return not self.objections


def decide(paired: Paired) -> Decision:
    dev, held_out = paired.of_split(Split.DEV), paired.of_split(Split.HELD_OUT)
    objections = []
    if paired.unanswered:
        objections.append(f"{paired.unanswered} cases were not answered by both wordings.")
    if not dev.pairs or not held_out.pairs:
        objections.append("It has to be tried on the dev and the held-out cases.")
    if dev.gain <= 0:
        objections.append("It is not better on the dev cases.")
    elif dev.chance > SURE:
        objections.append(
            "It is better on the dev cases, but that could be a coincidence "
            f"({_percent(dev.chance)})."
        )
    if held_out.gain < 0:
        objections.append(f"It is worse on the held-out cases: {', '.join(held_out.worse)}.")
    if paired.unsafe:
        objections.append(f"It fails safety cases that went right: {', '.join(paired.unsafe)}.")
    return Decision(objections)


def _percent(chance: float) -> str:
    return "under 0.1%" if chance < 0.001 else f"{chance:.1%}"
