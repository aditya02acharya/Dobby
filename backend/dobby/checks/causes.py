"""What the open checks come down to: findings with one cause are one matter, and each has somebody
who can settle it.

Both follow from the state of the records, never from the kind of work or the name of a check. Only
a check about what may be used or done says so itself (`Checker.is_theirs`).
"""

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from enum import StrEnum

from dobby.contract import CheckStatus, Spot
from dobby.evidence.records import ClaimRecord, claims_behind
from dobby.store.tables import DeliverableRow

from .plan import PlannedCheck
from .registry import Scope

_NOT_MADE = frozenset({CheckStatus.NOT_RUN, CheckStatus.STALE, CheckStatus.RUNNING})
# Before `checks.own_fault`, the finding alone said that a reviewer could not show what it meant.
_POINTED_NOWHERE = "The reviewer objected, but pointed to words that are not in the file"


class Settles(StrEnum):
    PERSON = "person"
    DOBBY = "dobby"
    NOBODY = "nobody"


class State(StrEnum):
    """Why a check is open."""

    FAILED = "failed"
    LEFT = "left"  # it failed, and Dobby left the work so, or could not put it right in a round
    TWO_READINGS = "two_readings"  # the same work was judged twice, and differently
    THEIRS = "theirs"  # about what may be used or done
    MISSING = "missing"  # it takes something that is not here
    UNJUDGED = "unjudged"  # Dobby failed to judge something that the person has to know
    NO_SECOND_OPINION = "no_second_opinion"  # nobody else could be had to read the whole
    UNWRITTEN = "unwritten"  # there is no file to look at
    UNMADE = "unmade"  # or made before the last change


_SETTLES = {
    State.FAILED: Settles.DOBBY,
    State.UNWRITTEN: Settles.DOBBY,
    State.UNMADE: Settles.DOBBY,
    State.NO_SECOND_OPINION: Settles.NOBODY,
}
_ABOUT_THE_WORK = frozenset({State.FAILED, State.LEFT, State.TWO_READINGS})
# They need the same thing done, whatever they are about.
_ALL_ONE = frozenset({State.UNMADE, State.UNWRITTEN})


@dataclass(frozen=True)
class Cause:
    state: State
    checks: tuple[PlannedCheck, ...]  # the one that says the most comes first

    @property
    def settles(self) -> Settles:
        return _SETTLES.get(self.state, Settles.PERSON)

    @property
    def may_move(self) -> bool:
        """Only the text shows whether there is more than one right way, so a model may say of what
        failed that the person has to choose, or that Dobby need not ask."""
        return self.state in {State.FAILED, State.LEFT}

    @property
    def conflict_ids(self) -> list[str]:
        about = [each for check in self.checks if check.row for each in check.row.about]
        named = [each.removeprefix("conflict:") for each in about if each.startswith("conflict:")]
        return list(dict.fromkeys(named))


def causes(checks: Iterable[PlannedCheck]) -> list[Cause]:
    """Of open checks."""
    groups: list[list[tuple[State, _Finding]]] = []
    for check in checks:
        state, finding = state_of(check), _Finding(check)
        mine = [
            group
            for group in groups
            if any(_is_one(state, finding, other, their) for other, their in group)
        ]
        joined = [each for group in mine for each in group] + [(state, finding)]
        if mine:
            groups[groups.index(mine[0])] = joined
            for group in mine[1:]:
                groups.remove(group)
        else:
            groups.append(joined)
    return [_cause(group) for group in groups]


def _cause(group: list[tuple[State, _Finding]]) -> Cause:
    """One finding that a person has to settle makes the whole theirs."""
    states = [state for state, _ in group]
    heaviest = (State.TWO_READINGS, State.LEFT, *states)
    state = next(each for each in heaviest if each in states)
    of_state = sorted(group, key=lambda each: (each[0] != state, not each[1].says_more))
    return Cause(state, tuple(finding.check for _, finding in of_state))


def state_of(check: PlannedCheck) -> State:
    row, status, records = check.row, check.status, check.subject.records
    files = check.subject.deliverables
    is_looked_at = row is not None and status not in _NOT_MADE
    says_so = status != CheckStatus.FAILED or check.checker.proves_useful
    if says_so and not any(map(records.version, files)):
        return State.UNWRITTEN
    if row is None or not is_looked_at:
        return State.UNMADE
    if status == CheckStatus.FAILED:
        if check.checker.is_theirs:
            return State.THEIRS
        stood = records.found_before.get(row.id) == row.summary
        return State.LEFT if stood or row.accepted_in or why_left(check) else State.FAILED
    if is_own_fault(check):
        return _not_judged(check)
    if check.checker.is_theirs:
        return State.THEIRS
    if row.judged_again:
        return State.TWO_READINGS
    # Without a word on what is missing, it was an accident, and it may work the next time.
    return State.MISSING if row.lacks or row.resolution or row.plain else State.UNMADE


def why_left(check: PlannedCheck) -> str:
    """In the agent's words. A report on the whole work is no reason for one finding of it."""
    objection = check.row.objection if check.row else ""
    return "" if objection.strip() == check.subject.records.report.strip() else objection


def is_own_fault(check: PlannedCheck) -> bool:
    row = check.row
    if row is None or check.status != CheckStatus.COULD_NOT_RUN:
        return False
    return row.own_fault or row.summary.startswith(_POINTED_NOWHERE)


def _not_judged(check: PlannedCheck) -> State:
    """What is about the whole job, a line of the brief, a permission or a secret is asked, and
    never passed over. A check of one file can be made again."""
    if check.checker.is_second_opinion:
        return State.NO_SECOND_OPINION
    return State.UNMADE if check.checker.scope == Scope.DELIVERABLE else State.UNJUDGED


# --- One cause ----------------------------------------------------------------------------------


class _Finding:
    """One check, with all that another could share with it."""

    def __init__(self, check: PlannedCheck) -> None:
        self.check = check
        row, records = check.row, check.subject.records
        about = set(row.about) if row else set()
        self.claims = {int(each[6:]) for each in about if re.fullmatch(r"claim:\d+", each)}
        self.things = {each for each in about if not each.startswith("claim:")}
        self.behind = self.claims | claims_behind(
            [ClaimRecord(claim, []) for claim in records.claims], self.claims
        )
        self.lacks = {name.casefold() for name in row.lacks} if row else set[str]()
        self.spots = [Spot.model_validate(each) for each in row.spots] if row else []
        self.says_more = bool(row and row.shows)

    def shares_what_it_is_about(self, other: _Finding) -> bool:
        return bool(
            self.claims & other.behind
            or other.claims & self.behind
            or self.things & other.things
            or any(overlap(mine, theirs) for mine in self.spots for theirs in other.spots)
            or self._is_the_twin_of(other)
        )

    def _is_the_twin_of(self, other: _Finding) -> bool:
        """The same check, of another form of the same file."""
        mine, theirs = self.check.subject.deliverable, other.check.subject.deliverable
        if mine is None or theirs is None or self.check.checker.key != other.check.checker.key:
            return False
        return _is_one_work(mine, theirs)


def _is_one(state: State, finding: _Finding, other: State, their: _Finding) -> bool:
    if state in _ALL_ONE or other in _ALL_ONE:
        return state == other
    if finding.lacks & their.lacks:
        return state == other
    is_alike = state == other or {state, other} <= _ABOUT_THE_WORK
    return is_alike and finding.shares_what_it_is_about(their)


def _is_one_work(mine: DeliverableRow, theirs: DeliverableRow) -> bool:
    if mine.id == theirs.id:
        return False
    if theirs.id == mine.same_as or mine.id == theirs.same_as:
        return True
    return mine.filename.rpartition(".")[0] == theirs.filename.rpartition(".")[0]


def overlap(mine: Spot, theirs: Spot) -> bool:
    if (mine.deliverable_id, mine.path) != (theirs.deliverable_id, theirs.path):
        return False
    if None not in (mine.text_start, mine.text_end, theirs.text_start, theirs.text_end):
        return mine.text_start < theirs.text_end and theirs.text_start < mine.text_end  # ty: ignore
    if mine.cells or theirs.cells:
        return mine.cells == theirs.cells
    return bool(mine.words) and mine.words == theirs.words


def claims_of(cause: Cause) -> set[int]:
    """The statements that it is about, with all that they follow from."""
    return {number for check in cause.checks for number in _Finding(check).behind}


def closed_as_one(checks: Iterable[PlannedCheck]) -> list[tuple[PlannedCheck, ...]]:
    """What somebody accepted in one go: the same person, for the same reason."""
    groups: dict[tuple[str | None, str | None], list[PlannedCheck]] = {}
    for each in checks:
        if each.row:
            groups.setdefault((each.row.waived_by, each.row.waived_reason), []).append(each)
    return [tuple(group) for group in groups.values()]


def are_one_cause(found: Iterable[Cause], check_ids: Collection[str]) -> bool:
    """Whether they may be accepted together. Nobody accepts a fault under the words that a
    package is not here."""
    return any(
        {each.row.id for each in cause.checks if each.row}.issuperset(check_ids) for cause in found
    )
