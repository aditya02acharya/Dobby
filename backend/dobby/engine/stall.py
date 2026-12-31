"""Noticing that a job runs without learning anything, and answering more firmly each time.

Pure functions over what was recorded. Progress means a result that was not there before, or
something made: a claim, a deliverable version, a passed check or a milestone. The loop counts
those. Only going round in circles can end the work; reading a lot cannot.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

UNWRITTEN = 20  # steps that made nothing, before the agent is told to write down what it has
PATIENCE = 6  # steps without anything new before the first reaction
_REPEATS = 3  # the same calls with the same results
_LONGEST_CYCLE = 4
MAKES = (  # the tools whose call leaves something behind
    "cite", "write_deliverable", "edit_deliverable", "register_file", "record_fact",
    "record_conflict", "record_progress",
)  # fmt: skip
SAYS_ONLY_DONE = (*MAKES, "take_note", "open_point", "keep_in_view")  # it is about the call itself
_AFTER_REACTION = 3  # steps given to each reaction before the next, firmer one


class Level(IntEnum):
    """What the engine does about it. Each level is tried only after the one before."""

    NONE = 0
    NUDGE = 1
    CHANGE_APPROACH = 2
    FRESH_CONTEXT = 3
    STOP = 4


RESPONSES = {
    Level.NUDGE: "Asked the agent to look at what it already has before repeating itself.",
    Level.CHANGE_APPROACH: "Required a different approach.",
    Level.FRESH_CONTEXT: "Started again from what is known, without the repeated attempts.",
    Level.STOP: "Stopped looking. What exists is being checked.",
}


@dataclass(frozen=True)
class Position:
    """Where the job stands. `steps` are fingerprints of calls and results, oldest first."""

    steps: Sequence[str]
    since_progress: int
    level: Level = Level.NONE
    since_reaction: int = 0  # steps since `level` was reached


def next_level(position: Position) -> Level:
    """The level after this step. It only climbs here; progress resets it to `NONE` elsewhere."""
    if position.level == Level.NONE:
        stuck = position.since_progress >= PATIENCE or repetition(position.steps) is not None
        return Level.NUDGE if stuck and position.since_progress >= _REPEATS else Level.NONE
    if position.level == Level.STOP or repetition(position.steps) is None:
        return position.level
    recent = position.steps[-position.since_reaction :] if position.since_reaction else ()
    still_repeating = len(recent) >= 2 and recent[-1] == recent[-2]
    if position.since_reaction >= _AFTER_REACTION or still_repeating:
        return Level(position.level + 1)
    return position.level


def repetition(steps: Sequence[str]) -> int | None:
    """The period with which the last steps repeat, or None. 1 is the same step over and over."""
    if len(steps) >= _REPEATS and len(set(steps[-_REPEATS:])) == 1:
        return 1
    for period in range(2, _LONGEST_CYCLE + 1):
        if len(steps) >= 2 * period and steps[-period:] == steps[-2 * period : -period]:
            return period
    return None


def obstacle(position: Position, last_tools: Sequence[str]) -> str:
    """What is in the way, in words for a person."""
    tools = ", ".join(dict.fromkeys(last_tools))
    match repetition(position.steps):
        case 1:
            return f"The same step ({tools or 'only text'}) keeps giving the same result."
        case int(period):
            return f"The work goes round in a circle of {period} steps ({tools})."
    return f"{position.since_progress} steps have produced nothing new."
