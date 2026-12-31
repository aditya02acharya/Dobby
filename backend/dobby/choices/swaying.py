"""What would change the result, the likeliest first.

A result is close when something small does: a value a little off, one step more or less of an
importance that nobody stated, or anything that is not known.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property

from dobby.contract import Importance

from .matter import YES_OR_NO, Criterion, Option
from .weighing import WEIGHT, Weighed, reach

_LEVELS = tuple(WEIGHT)
_SMALL = 0.05  # of a value that somebody measured
_SMALL_IF_JUDGED = 0.2  # of one that Dobby judged
_WORTH_SAYING = 0.5  # nobody expects a value to move by more


@dataclass(frozen=True)
class Shift:
    """One importance that, set to this, gives another result."""

    criterion: Criterion
    to: Importance
    winner: Option | None

    @property
    def steps(self) -> int:
        return abs(_LEVELS.index(self.to) - _LEVELS.index(self.criterion.importance))


@dataclass(frozen=True)
class Move:
    """One value that, once it gets there, gives another result."""

    option: Option
    criterion: Criterion
    to: float
    share: float  # of what it is now
    breaks_limit: bool
    is_small: bool


@dataclass(frozen=True)
class Swaying:
    weighed: Weighed

    @cached_property
    def shifts(self) -> list[Shift]:
        """The smallest steps first, and what nobody stated before what somebody did."""
        weighed, found = self.weighed, []
        for criterion in weighed.matter.criteria:
            for level in _LEVELS:
                if level == criterion.importance or not _is_an_answer(criterion, level):
                    continue
                other = Weighed(weighed.matter.with_importance(criterion.name, level)).winner
                if other != weighed.winner:
                    found.append(Shift(criterion, level, other))
        return sorted(
            found, key=lambda each: (each.steps, not each.criterion.is_assumed, each.winner is None)
        )

    @cached_property
    def guessed(self) -> Shift | None:
        """An importance that nobody stated, where one step already gives another result. That is
        what a person has to be asked."""
        near = (each for each in self.shifts if each.steps == 1 and each.criterion.is_assumed)
        return next(near, None)

    @cached_property
    def moves(self) -> list[Move]:
        return sorted(self._moves(), key=lambda each: each.share)

    def _moves(self) -> Iterator[Move]:
        weighed, winner = self.weighed, self.weighed.winner
        if winner is None:
            return
        for at, criterion in enumerate(weighed.matter.criteria):
            if criterion.unit == YES_OR_NO:
                continue  # it does not move a little
            mine = winner.values[at]
            if criterion.limit is not None and mine.is_known:
                yield from self._to(winner, at, criterion.limit, breaks_limit=True)
            for rival in weighed.rivals:
                lead = weighed.lead(winner, rival).likely
                own, their = reach(criterion, mine, rival.values[at], lead)
                yield from self._to(winner, at, own)
                yield from self._to(rival, at, their)

    def _to(
        self, option: Option, at: int, to: float, *, breaks_limit: bool = False
    ) -> Iterator[Move]:
        value, criterion = option.values[at], self.weighed.matter.criteria[at]
        if to <= 0 or not value.is_known or not value.middle:
            return
        share = abs(to - value.middle) / abs(value.middle)
        small = _SMALL if value.claim is not None else _SMALL_IF_JUDGED
        if share <= _WORTH_SAYING:
            # A rent just under the limit is no nearer to being out: it is what it is.
            yield Move(
                option, criterion, to, share, breaks_limit, share < small and not breaks_limit
            )

    @cached_property
    def is_close(self) -> bool:
        weighed = self.weighed
        winner = weighed.winner
        if winner is None:
            return True
        return bool(
            weighed.rivals_that_could
            or weighed.may_break(winner)
            or self.guessed
            or any(each.is_small for each in self.moves)
        )


def _is_an_answer(criterion: Criterion, level: Importance) -> bool:
    """What nobody stated may count more or less than assumed, but the agent did not name it for
    nothing. A person may still say that it counts for nothing."""
    return level != Importance.NONE or not criterion.is_assumed
