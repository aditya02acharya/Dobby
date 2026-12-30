"""Whether an open point is put to a person or only noted. The model says what is open and what a
wrong guess would change; this decides, so a wrong word of the model moves a point between the two
and can never make it disappear."""

from collections.abc import Sequence
from dataclasses import dataclass

from dobby.contract import Effect

AT_START, LATER = 2, 3  # points with a guess that may wait for an answer at the same time
WEIGHT = {effect: position for position, effect in enumerate(Effect)}  # the heaviest first


_NO_GUESS = frozenset({"none", "n/a", "na", "null", "nothing", "no assumption", "unknown"})


@dataclass(frozen=True)
class Point:
    assumption: str
    changes: Effect


def guess_in(assumption: str) -> str:
    """What is assumed. Models write "None" where they were told to leave it empty, and a point
    without a guess must not pass for one with it."""
    said = assumption.strip()
    word = said.strip(" .-\u2013\u2014").casefold()
    return "" if not word or word in _NO_GUESS else said


def asked(points: Sequence[Point], *, already: int, most: int, short_answer: bool) -> list[bool]:
    """One answer for each point, in their order.

    Without a guess there is nothing to go on with, so the point is always asked. With one, only
    when a wrong guess would change the recipient, the cost or the result, and there is room among
    the `most`, of which `already` are taken. A short answer never waits for something it can guess.
    """
    room = 0 if short_answer else max(0, most - already)
    guessed = [
        index
        for index, point in enumerate(points)
        if point.assumption.strip() and point.changes != Effect.LITTLE
    ]
    chosen = set(sorted(guessed, key=lambda index: WEIGHT[points[index].changes])[:room])
    return [not point.assumption.strip() or index in chosen for index, point in enumerate(points)]
