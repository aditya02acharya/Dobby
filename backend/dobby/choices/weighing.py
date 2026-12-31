"""Which option comes first, and how firmly.

Two options are compared directly: in each criterion, the share by which one is better than the
other counts as often as the criterion's importance says. A tenth less to pay therefore weighs as
much as a tenth less to wait, if both count the same. Two things follow. The unit does not matter,
and what a third option is like never changes which of two is better, so an option that nobody
would take cannot change the winner.

A value that nobody knows counts for neither side. How far it could reach decides whether the
result is close.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from dobby.contract import Importance

from .matter import Criterion, Matter, Option, Value

WEIGHT = {
    Importance.NONE: 0,
    Importance.LITTLE: 1,
    Importance.SOME: 2,
    Importance.MUCH: 4,
    Importance.MOST: 8,
}
NOTHING = 1e-9


@dataclass(frozen=True)
class Lead:
    """By how much one option is ahead of another: as things are taken to be, and at the least and
    the most that ranges and unknown values leave open."""

    least: float = 0.0
    likely: float = 0.0
    most: float = 0.0

    def __add__(self, other: Lead) -> Lead:
        return Lead(self.least + other.least, self.likely + other.likely, self.most + other.most)


@dataclass(frozen=True)
class Weighed:
    matter: Matter

    def lead(self, one: Option, other: Option) -> Lead:
        return sum(self.leads(one, other), Lead())

    def leads(self, one: Option, other: Option) -> list[Lead]:
        """The same by criterion."""
        return [
            _lead(criterion, mine, theirs, WEIGHT[criterion.importance])
            for criterion, mine, theirs in self._beside(one, other)
        ]

    def _beside(self, one: Option, other: Option) -> list[tuple[Criterion, Value, Value]]:
        return list(zip(self.matter.criteria, one.values, other.values, strict=True))

    @cached_property
    def standing(self) -> list[Option]:
        """Those that do not break a limit."""
        return [each for each in self.matter.options if not self.breaks(each)]

    def breaks(self, option: Option) -> list[int]:
        """The criteria, by position, whose limit it surely does not keep to."""
        return [
            at
            for at, (criterion, value) in enumerate(self._limited(option))
            if value.is_known and not _keeps(criterion, _best(criterion, value))
        ]

    def may_break(self, option: Option) -> list[int]:
        """The same where that is not known."""
        return [
            at
            for at, (criterion, value) in enumerate(self._limited(option))
            if criterion.limit is not None
            and (not value.is_known or not _keeps(criterion, _worst(criterion, value)))
            and at not in self.breaks(option)
        ]

    def _limited(self, option: Option) -> list[tuple[Criterion, Value]]:
        return list(zip(self.matter.criteria, option.values, strict=True))

    @cached_property
    def winner(self) -> Option | None:
        """The one that is ahead of each of the others."""
        return next(
            (
                each
                for each in self.standing
                if all(
                    self.lead(each, other).likely > NOTHING
                    for other in self.standing
                    if other is not each
                )
            ),
            None,
        )

    @cached_property
    def rivals(self) -> list[Option]:
        """All others that keep to the limits, the nearest first. Without a winner, those that are
        ahead of the most."""
        winner = self.winner
        if winner is not None:
            others = [each for each in self.standing if each is not winner]
            return sorted(others, key=lambda each: (self.lead(winner, each).likely, each.name))
        return sorted(self.standing, key=lambda each: (-self._beats(each), each.name))

    def _beats(self, option: Option) -> int:
        return sum(
            self.lead(option, other).likely > NOTHING
            for other in self.standing
            if other is not option
        )

    @cached_property
    def rivals_that_could(self) -> list[Option]:
        """Those that come out ahead if what is not known, or known as a range, turns out so."""
        winner = self.winner
        if winner is None:
            return []
        return [each for each in self.rivals if self.lead(winner, each).least <= NOTHING]

    def beaten_by(self, option: Option) -> Option | None:
        """An option that surely is as good or better in everything, also in what does not count: a
        reader sees every value."""
        return next(
            (
                other
                for other in self.standing
                if other is not option
                and all(
                    _lead(criterion, mine, theirs, 1).least >= -NOTHING
                    for criterion, mine, theirs in self._beside(other, option)
                )
                and self.lead(other, option).likely > NOTHING
            ),
            None,
        )


def reach(criterion: Criterion, mine: Value, theirs: Value, lead: float) -> tuple[float, float]:
    """The value of mine at which my lead is used up, and the value of theirs that does the same.
    0 where no value does."""
    weight = WEIGHT[criterion.importance]
    if not weight or not mine.is_known or not theirs.is_known:
        return 0.0, 0.0
    a, b = mine.middle, theirs.middle
    left = _share(criterion, a, b) - lead / weight  # the share by which I may still be better
    if a <= 0 or b <= 0 or left <= -1:
        return 0.0, 0.0
    if criterion.better == "low":
        left = -left
    # left = (a - b) / max(a, b), solved for a and for b
    if left >= 1:
        return 0.0, 0.0
    of_mine = b / (1 - left) if left >= 0 else b * (1 + left)
    of_theirs = a * (1 - left) if left >= 0 else a / (1 + left)
    return of_mine, of_theirs


def _lead(criterion: Criterion, mine: Value, theirs: Value, weight: int) -> Lead:
    if not (mine.is_known and theirs.is_known):
        return Lead(-weight, 0.0, weight)
    return Lead(
        weight * _share(criterion, _worst(criterion, mine), _best(criterion, theirs)),
        weight * _share(criterion, mine.middle, theirs.middle),
        weight * _share(criterion, _best(criterion, mine), _worst(criterion, theirs)),
    )


def _share(criterion: Criterion, mine: float, theirs: float) -> float:
    """The difference as a share of the larger one. From -1 to 1."""
    larger = max(abs(mine), abs(theirs))
    if not larger:
        return 0.0
    share = max(-1.0, min(1.0, (mine - theirs) / larger))
    return share if criterion.better == "high" else -share


def _best(criterion: Criterion, value: Value) -> float:
    low, high = value.ends
    return high if criterion.better == "high" else low


def _worst(criterion: Criterion, value: Value) -> float:
    low, high = value.ends
    return low if criterion.better == "high" else high


def _keeps(criterion: Criterion, value: float) -> bool:
    if criterion.limit is None:
        return True
    return value >= criterion.limit if criterion.better == "high" else value <= criterion.limit


def order(weighed: Weighed) -> Sequence[Option]:
    """As a person reads them: the winner, the others by how near they come, and what is out."""
    if weighed.matter.of_people:
        return weighed.matter.options
    first = [weighed.winner] if weighed.winner else []
    out = [each for each in weighed.matter.options if each not in weighed.standing]
    return [*first, *weighed.rivals, *out]
