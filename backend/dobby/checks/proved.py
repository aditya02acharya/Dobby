"""Which of the things that checks proved are told first, beside what nobody tried."""

from collections.abc import Iterable, Sequence

from dobby.contract import CheckStatus

from .plan import PlannedCheck
from .registry import Scope

NO_READER = "Nobody it is for has tried it."
NO_OTHER_BROWSER = "It was not opened in Safari or Firefox."
NO_OTHER_MODEL = "No other model checked the answers, only the one that wrote them."
USUAL = frozenset({NO_READER, NO_OTHER_BROWSER, NO_OTHER_MODEL})

_MOST = 4  # of each; the rest stands with its check
_LOOKED = frozenset(
    {CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN, CheckStatus.WAIVED}
)


def shown(planned: Sequence[PlannedCheck]) -> list[str]:
    """Only what still holds: a result that something has overtaken proves nothing."""
    return _first(
        each.row.shows
        for each in _most_telling(planned)
        if each.row and each.status == CheckStatus.PASSED
    )


def not_tried(planned: Sequence[PlannedCheck]) -> list[str]:
    return _first(each for each in _untried(planned) if each not in USUAL)


def usual(planned: Sequence[PlannedCheck]) -> list[str]:
    """What holds for every result of its kind. A person has read it once, and it changes nothing
    that they do with this one."""
    return _first(each for each in _untried(planned) if each in USUAL)


def _untried(planned: Sequence[PlannedCheck]) -> list[str]:
    return [
        sentence
        for each in _most_telling(planned)
        if each.row and each.status in _LOOKED
        for sentence in each.row.not_tried
    ]


def _first(sentences: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(filter(None, sentences)))[:_MOST]


def _most_telling(planned: Sequence[PlannedCheck]) -> list[PlannedCheck]:
    """A check made for one kind of result says more about it than one that fits every file."""

    def breadth(each: PlannedCheck) -> tuple[bool, int]:
        return each.checker.scope != Scope.DELIVERABLE, len(each.checker.kinds)

    return sorted(planned, key=breadth)
