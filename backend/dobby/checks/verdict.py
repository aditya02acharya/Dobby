"""The decision about a job, as a function of its records, in the words that stay on record."""

from collections.abc import Sequence
from datetime import datetime

from dobby.contract import ActionStatus, CheckStatus, EndedBy, Gap, JobStatus, Outcome
from dobby.jobs.guesses import open_guesses

from .causes import Cause, Settles, State, closed_as_one
from .disclosures import handed_in_with, judged_alone
from .gaps import gap
from .left_open import LeftOpen
from .matters import Matter
from .plan import PlannedCheck
from .proved import not_tried, shown, usual
from .records import JobRecords
from .words import ended, headline, summary


def outcome_of(left: LeftOpen, planned: Sequence[PlannedCheck], at: datetime) -> Outcome:
    """Without its digest."""
    records, status = left.records, left.status
    report, proved, unread = records.report, shown(planned), _unread(left)
    is_alone = status == JobStatus.BLOCKED or records.told_above(records.deliverables)
    was_handed_in = left.ended_by == EndedBy.HANDED_IN
    if is_alone and was_handed_in and records.headline and not left.headline:
        # What stood in its way, or what was wrong with a person's file, stands nowhere else.
        report = f"{ended(records.headline)} {report}".strip()
    accepted = closed_as_one(each for each in planned if each.status == CheckStatus.WAIVED)
    gaps = _gaps(left)
    return Outcome(
        status=status,
        headline=headline(status, gaps, len(accepted), left.headline),
        ended_by=left.ended_by,
        summary=summary(records, planned, proved),
        gaps=gaps,
        guesses=open_guesses(
            records.clauses, records.questions, records.claims, records.evidence, records.material
        ),
        sent=sent(records),
        disclosures=[each.text for each in left.told],
        said=handed_in_with(report),
        shown=proved,
        not_tried=[*unread, *not_tried(planned)],
        # Once is enough.
        usual=[*usual(planned), *([] if unread else judged_alone(records, list(planned)))],
        decided_at=at,
    )


def sent(records: JobRecords) -> list[str]:
    return [each.id for each in records.every_action if each.status == ActionStatus.CONFIRMED]


def status_of(
    records: JobRecords,
    planned: Sequence[PlannedCheck],
    found: Sequence[Cause],
    matters: Sequence[Matter],
    *,
    stopped: bool,
) -> JobStatus:
    """The decision itself. That nobody else could be had to read the whole keeps no job from
    being complete; everything else does."""
    is_open = matters or any(each.settles != Settles.NOBODY for each in found)
    if stopped:
        return JobStatus.CANCELLED
    if not _useful(records, planned):
        return JobStatus.BLOCKED
    return JobStatus.COMPLETE if planned and not is_open else JobStatus.PARTIAL


def _gaps(left: LeftOpen) -> list[Gap]:
    """The exact record, check by check. Only what one package would settle is one gap."""
    gaps = [each.gap for each in left.matters]
    for cause in left.causes:
        if cause.settles == Settles.NOBODY:
            continue
        is_one = cause.state == State.MISSING and all(c.row and c.row.lacks for c in cause.checks)
        gaps += [gap(cause.checks)] if is_one else [gap([each]) for each in cause.checks]
    return gaps


def _unread(left: LeftOpen) -> list[str]:
    is_unread = any(each.settles == Settles.NOBODY for each in left.causes)
    return ["No second model has judged the result as a whole."] if is_unread else []


def _useful(records: JobRecords, planned: Sequence[PlannedCheck]) -> bool:
    """Whether a person has something: a file that opens, or an effect they can rely on."""
    broken = {
        each.subject.deliverable.id
        for each in planned
        if each.checker.proves_useful
        and each.status == CheckStatus.FAILED
        and each.subject.deliverable
    }
    written = any(
        version.size_bytes > 0 and deliverable_id not in broken
        for deliverable_id, version in records.versions.items()
    )
    return written or any(each.status == ActionStatus.CONFIRMED for each in records.actions)
