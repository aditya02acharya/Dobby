"""Which checks a job needs, and what each stored result is worth now."""

from collections.abc import Iterator
from dataclasses import dataclass

from dobby.contract import CheckStatus
from dobby.store.tables import CheckRow

from .basis import basis
from .records import JobRecords, Subject
from .registry import Checker, Registry, Scope

_RESULTS = frozenset(
    {CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.WAIVED, CheckStatus.COULD_NOT_RUN}
)
_CLOSED = frozenset({CheckStatus.PASSED, CheckStatus.WAIVED})

type Key = tuple[str, str | None, str | None]


@dataclass(frozen=True)
class PlannedCheck:
    checker: Checker
    subject: Subject
    basis: str
    row: CheckRow | None  # None: needed, and nobody has planned it yet

    @property
    def status(self) -> CheckStatus:
        """What the stored result is worth now, whatever the stored status says."""
        if self.row is None:
            return CheckStatus.NOT_RUN
        if self.row.status in _RESULTS and self.row.basis != self.basis:
            return CheckStatus.STALE
        if self.row.status == CheckStatus.WAIVED and not self.row.waived_by:
            return CheckStatus.NOT_RUN  # only a person can waive
        return self.row.status

    @property
    def is_closed(self) -> bool:
        return self.status in _CLOSED

    @property
    def is_due(self) -> bool:
        """Failures of unchanged work are not looked at again; what could not be looked at is,
        unless that is because two readings of the same work differed."""
        if self.status == CheckStatus.COULD_NOT_RUN and self.row and self.row.judged_again:
            return False
        return not self.is_closed and self.status != CheckStatus.FAILED

    @property
    def name(self) -> str:
        if self.subject.clause is not None:
            return f"Requirement {self.subject.clause.number}"
        return self.checker.name

    @property
    def description(self) -> str:
        return self.subject.clause.text if self.subject.clause else self.checker.description


def planned_checks(registry: Registry, records: JobRecords) -> list[PlannedCheck]:
    """Every check the job needs, worked out from the records and not from what was planned."""
    rows: dict[Key, CheckRow] = {
        (row.runner, row.deliverable_id, row.clause_id): row for row in records.checks
    }
    return [
        PlannedCheck(checker, subject, basis(checker, subject), rows.get(_key(checker, subject)))
        for checker in registry
        if checker.is_asked_for(records.job.rules_version)
        for subject in _subjects(checker, records)
        if checker.applies(subject)
    ]


def _subjects(checker: Checker, records: JobRecords) -> Iterator[Subject]:
    match checker.scope:
        case Scope.JOB:
            yield Subject(records)
        case Scope.CLAUSE:
            for clause in records.active_clauses:
                if clause.required:
                    yield Subject(records, clause=clause)
        case Scope.DELIVERABLE:
            for deliverable in records.deliverables:
                yield Subject(records, deliverable=deliverable)


def _key(checker: Checker, subject: Subject) -> Key:
    return (
        checker.key,
        subject.deliverable.id if subject.deliverable else None,
        subject.clause.id if subject.clause else None,
    )
