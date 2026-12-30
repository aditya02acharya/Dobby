"""What an instruction still counts for. Pure functions over the rows of a job.

A person's words stay in force, word for word, until a person takes them back. The brief can stand
in for them once it says the same in lines that a person has agreed to.
"""

from collections.abc import Iterable, Iterator, Sequence

from dobby.contract import ClauseOrigin, CommandKind, CommandStatus, Standing
from dobby.evidence.figures import figures, spelled_figures
from dobby.evidence.guards import negation
from dobby.evidence.normalise import normalise
from dobby.evidence.sentences import sentences
from dobby.store.tables import ClauseRow, CommandRow

INSTRUCTIONS = frozenset({CommandKind.STEER, CommandKind.REVISE})
_AGREED = frozenset({ClauseOrigin.WRITTEN, ClauseOrigin.CONFIRMED})
_AT_ONCE = 10  # in one question of the last check
_LEFT_OVER = 1  # word of a sentence that need not stand beside a line: "Also list the depots"


def standing(command: CommandRow, clauses: Sequence[ClauseRow]) -> Standing:
    if command.withdrawn_at is not None:
        return Standing.WITHDRAWN
    beside = [each.words for each in _read_from(command, clauses) if each.origin in _AGREED]
    if command.covered_by or _all_beside(command.text, beside):
        return Standing.COVERED
    return Standing.IN_FORCE


def lines_of(command: CommandRow, clauses: Iterable[ClauseRow]) -> list[int]:
    """Numbers of the lines that were read from it or that it changes."""
    return [
        clause.number
        for clause in clauses
        if clause.active
        and (
            clause.command_id == command.id
            or any(later["command_id"] == command.id for later in clause.changed_by)
        )
    ]


def in_view(commands: Iterable[CommandRow], clauses: Sequence[ClauseRow]) -> list[CommandRow]:
    """Those the lead reads word for word."""
    return [
        each
        for each in _that_say_something(commands)
        if standing(each, clauses) == Standing.IN_FORCE
    ]


def for_last_check(
    commands: Iterable[CommandRow], clauses: Sequence[ClauseRow], round_number: int
) -> list[list[CommandRow]]:
    """What the last check asks about, in groups that one question can hold: the instructions of
    this round, and older ones with a sentence that stands beside no line. The others are judged
    through their lines."""
    asked = [
        each
        for each in _that_say_something(commands)
        if standing(each, clauses) != Standing.WITHDRAWN
        and (each.round == round_number or not _all_beside(each.text, _beside(each, clauses)))
    ]
    return [asked[start : start + _AT_ONCE] for start in range(0, len(asked), _AT_ONCE)]


def _that_say_something(commands: Iterable[CommandRow]) -> Iterator[CommandRow]:
    for each in commands:
        if each.kind in INSTRUCTIONS and each.status == CommandStatus.APPLIED and each.text.strip():
            yield each


def _read_from(command: CommandRow, clauses: Iterable[ClauseRow]) -> list[ClauseRow]:
    return [each for each in clauses if each.active and each.command_id == command.id]


def _beside(command: CommandRow, clauses: Sequence[ClauseRow]) -> list[str]:
    changed = [
        later["words"]
        for clause in clauses
        if clause.active
        for later in clause.changed_by
        if later["command_id"] == command.id
    ]
    return [*(each.words for each in _read_from(command, clauses)), *changed]


def _all_beside(text: str, words: Sequence[str]) -> bool:
    """Whether nothing in `text` would be lost if only the lines with these words were read."""
    if not words:
        return False
    found = [normalise(each).text.strip(" .") for each in words]
    for start, end in sentences(text, 0, len(text)):
        rest = normalise(text[start:end]).text
        for each in found:
            rest = rest.replace(each, " ")
        left = [word for word in rest.split() if any(map(str.isalnum, word))]
        if len(left) > _LEFT_OVER or _matters(rest):
            return False
    return True


def _matters(rest: str) -> bool:
    return bool(negation(rest) or figures(rest) or spelled_figures(rest))
