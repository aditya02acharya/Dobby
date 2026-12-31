"""How well jobs go, from records only.

"Verified" means that a person looked at the result and judged it. What Dobby says about its own
work is the thing being measured, so it never counts as proof. Small numbers are shown as counts
with "too little evidence", not as percentages.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from statistics import median

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    ActionStatus,
    JobMode,
    JobStatus,
    LearningReport,
    Rate,
    StrandRole,
)
from dobby.store.session import Database
from dobby.store.tables import (
    ActionRow,
    DeliverableRow,
    JobBudgetRow,
    JobRow,
    KeptRow,
    QuestionRow,
    StrandRow,
    TrialRow,
    VerdictRow,
)

from .judged import latest_outcome
from .statistics import ENOUGH, rate

_APPROVED = (
    ActionStatus.APPROVED,
    ActionStatus.EXECUTING,
    ActionStatus.CONFIRMED,
    ActionStatus.FAILED,
    ActionStatus.UNKNOWN,
)


_FINISHED = JobRow.status.in_(FINAL_STATUSES) & (JobRow.status != JobStatus.CANCELLED)


@dataclass(frozen=True)
class _Job:
    id: str
    model: str
    mode: JobMode
    status: JobStatus
    working_seconds: float
    spent_usd: Decimal
    unknown_calls: int
    right: bool | None  # the person's verdict on what Dobby said about the job

    @property
    def verified(self) -> bool:
        return self.status == JobStatus.COMPLETE and self.right is True


class Reports:
    def __init__(self, database: Database) -> None:
        self._database = database

    async def current(self) -> LearningReport:
        async with self._database.session() as session:
            jobs = await _finished_jobs(session)
            kinds = await _kinds(session)
            asked = await _questions(session)
            approved, denied = await _decisions(session)
            improver = await _improver(session)
        judged = [job for job in jobs if job.right is not None]
        verified = [job for job in judged if job.verified]
        spent = sum((job.spent_usd for job in judged), Decimal(0))
        complete = [job.working_seconds / 60 for job in jobs if job.status == JobStatus.COMPLETE]
        return LearningReport(
            checked_jobs=len(judged),
            verified_completion=_rates(judged, kinds),
            confident_errors=sum(
                job.status == JobStatus.COMPLETE and not job.right for job in judged
            ),
            needless_refusals=sum(
                job.status == JobStatus.BLOCKED and not job.right for job in judged
            ),
            cost_per_verified_usd=spent / len(verified) if verified else None,
            median_minutes=round(median(complete), 1) if complete else None,
            interruptions_per_job=(
                round((asked + approved + denied) / len(jobs), 2) if jobs else None
            ),
            approval_rate=(approved / (approved + denied) if approved + denied >= ENOUGH else None),
            improver=improver,
            notes=_notes(jobs, judged, approved + denied),
        )


def _rates(judged: list[_Job], kinds: dict[str, list[str]]) -> list[Rate]:
    """All work, then each model, then each model on each kind of work."""
    groups: dict[tuple[str, str], list[_Job]] = defaultdict(list)
    for job in judged:
        groups["", ""].append(job)
        groups[job.model, ""].append(job)
        for kind in kinds.get(job.id, ["answer"] if job.mode == JobMode.DIRECT else []):
            groups[job.model, kind].append(job)
    return [
        rate(
            ", ".join(filter(None, (model, kind))) or "All work",
            sum(job.verified for job in jobs),
            len(jobs),
            model=model,
            deliverable_kind=kind,
        )
        for (model, kind), jobs in sorted(groups.items(), key=lambda group: group[0])
    ]


def _notes(jobs: list[_Job], judged: list[_Job], decisions: int) -> list[str]:
    notes = []
    if len(judged) < ENOUGH:
        notes.append(
            f"Too little evidence to judge: {len(judged)} of {len(jobs)} finished jobs have a "
            f"verdict from a person, and rates need at least {ENOUGH}. Mark results as right or "
            "wrong to add to it."
        )
    claimed = [job for job in judged if job.status == JobStatus.COMPLETE]
    if claimed:
        right = sum(job.verified for job in claimed)
        of = f"Of {len(claimed)} {'job' if len(claimed) == 1 else 'jobs'}"
        were = "was" if right == 1 else "were"
        notes.append(f"{of} called complete and then judged, {right} {were} right.")
    if unknown := sum(job.unknown_calls for job in judged):
        notes.append(f"The cost of {unknown} model calls is not known, so real costs are higher.")
    if 0 < decisions < ENOUGH:
        notes.append(f"Only {decisions} actions were decided, too few for an approval rate.")
    return notes


async def _finished_jobs(session: AsyncSession) -> list[_Job]:
    # A person may have chosen another model for the next round, which has done nothing yet.
    worked = (
        select(StrandRow.model)
        .where(StrandRow.job_id == JobRow.id, StrandRow.role == StrandRole.LEAD)
        .limit(1)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(
            JobRow.id,
            func.coalesce(worked, JobRow.model),
            JobRow.mode,
            JobRow.status,
            JobRow.working_seconds,
            func.coalesce(JobBudgetRow.spent_usd, 0),
            func.coalesce(JobBudgetRow.unknown_calls, 0),
            VerdictRow.correct,
        )
        .outerjoin(JobBudgetRow, JobBudgetRow.job_id == JobRow.id)
        .outerjoin(VerdictRow, VerdictRow.outcome_id == latest_outcome())
        .where(_FINISHED)
    )
    return [_Job(*row) for row in rows]


async def _kinds(session: AsyncSession) -> dict[str, list[str]]:
    found: dict[str, list[str]] = defaultdict(list)
    query = select(DeliverableRow.job_id, DeliverableRow.kind).distinct()
    for job_id, kind in await session.execute(query):
        found[job_id].append(kind.value)
    return found


async def _questions(session: AsyncSession) -> int:
    """Those put to a person. What was only noted interrupted nobody."""
    query = (
        select(func.count()).select_from(QuestionRow).join(JobRow, JobRow.id == QuestionRow.job_id)
    )
    return await session.scalar(query.where(_FINISHED, QuestionRow.asked)) or 0


async def _decisions(session: AsyncSession) -> tuple[int, int]:
    """Actions of finished jobs that a person approved and denied. Those that policy allowed
    interrupted nobody."""
    query = (
        select(ActionRow.status, func.count())
        .join(JobRow, JobRow.id == ActionRow.job_id)
        .where(ActionRow.decided_by_id.is_not(None), _FINISHED)
        .group_by(ActionRow.status)
    )
    counts = {row[0]: row[1] for row in await session.execute(query)}
    return sum(counts.get(status, 0) for status in _APPROVED), counts.get(ActionStatus.DENIED, 0)


async def _improver(session: AsyncSession) -> list[Rate]:
    """How often each version of the improver proposed something that proved better."""
    tried: Counter[tuple[str, str]] = Counter()
    better: Counter[tuple[str, str]] = Counter()
    done = select(TrialRow.subject, TrialRow.conclusion, KeptRow.suggested_by).outerjoin(
        KeptRow, KeptRow.id == TrialRow.subject
    )
    # A sentence for which there was no task says nothing about whoever suggested it. A version that
    # found nothing to suggest in a record of the comparison does.
    was_measured = (TrialRow.cases > 0) | TrialRow.subject.startswith("improver:")
    for subject, conclusion, suggested_by in await session.execute(
        done.where(TrialRow.status == "done", was_measured)
    ):
        if subject.startswith("improver:"):
            group = subject.split(":")[1], "same problems for every version"
        elif suggested_by:
            group = suggested_by, "suggestions from real jobs"
        else:
            continue
        tried[group] += 1
        better[group] += conclusion == "better"
    return [
        rate(f"{version}, {on}", better[version, on], total, version=version, on=on)
        for (version, on), total in sorted(tried.items())
    ]
