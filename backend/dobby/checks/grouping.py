"""One missing package can leave several checks without an answer. For a person that is one gap."""

from collections.abc import Iterable

from dobby.contract import CheckStatus

from .plan import PlannedCheck

# In any other state, what it lacked last time is no longer why it is open.
_FOR_WANT = frozenset({CheckStatus.COULD_NOT_RUN, CheckStatus.WAIVED})


def together(checks: Iterable[PlannedCheck]) -> list[list[PlannedCheck]]:
    """Checks of one file that lack the same package and stand alike are one group; every other
    check is one by itself. The first of a group is the one that says the most."""
    groups: list[tuple[set[str], list[PlannedCheck]]] = []
    for check in checks:
        wants = check.row is not None and check.status in _FOR_WANT
        lacks = {name.casefold() for name in check.row.lacks} if check.row and wants else set()
        shared = next((each for each in groups if _is_one(each, lacks, check)), None)
        if shared is None:
            groups.append((lacks, [check]))
            continue
        shared[0].update(lacks)
        shared[1].append(check)
    return [
        sorted(group, key=lambda each: not (each.row and each.row.shows)) for _, group in groups
    ]


def _is_one(
    group: tuple[set[str], list[PlannedCheck]], lacks: set[str], check: PlannedCheck
) -> bool:
    known, (first, *_) = group
    return not known.isdisjoint(lacks) and _standing(first) == _standing(check)


def _standing(check: PlannedCheck) -> tuple[object, ...]:
    """What was accepted for another reason, or by somebody else, was accepted apart."""
    row, deliverable = check.row, check.subject.deliverable
    accepted = (row.waived_by, row.waived_reason) if row else ()
    return deliverable.id if deliverable else None, check.status, *accepted
