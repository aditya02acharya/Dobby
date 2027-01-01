"""Jobs in brief, for lists. A list of any length takes the same number of queries."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.holding import is_put_to_a_person
from dobby.actions.policy import limits_of
from dobby.contract import (
    CheckStatus,
    DeliverableKind,
    Digest,
    EffectiveLimits,
    JobCard,
    Settings,
)
from dobby.core.characters import cut
from dobby.deliverables.present import present_in
from dobby.store.job_state import is_final
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClauseRow,
    DeliverableRow,
    DeliverableVersionRow,
    JobBudgetRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
)

from .asked import still_open

_CLOSED = frozenset({CheckStatus.PASSED, CheckStatus.WAIVED})
_LONGEST_REQUEST = 500  # characters of it on a card; a request may hold a whole document


@dataclass
class _Tally:
    clauses: list[ClauseRow] = field(default_factory=list)
    failed_checks: int = 0
    by_clause: dict[str, list[CheckStatus]] = field(default_factory=lambda: defaultdict(list))
    kinds: list[DeliverableKind] = field(default_factory=list)
    needs: int = 0
    gaps: int = 0
    left: Digest = field(default_factory=Digest)  # of a job that ended, without what was answered
    spent: Decimal = Decimal(0)


async def cards(session: AsyncSession, jobs: Sequence[JobRow], settings: Settings) -> list[JobCard]:
    if not jobs:
        return []
    ids = [job.id for job in jobs]
    tallies: dict[str, _Tally] = defaultdict(_Tally)
    for clause in await session.scalars(select(ClauseRow).where(ClauseRow.job_id.in_(ids))):
        tallies[clause.job_id].clauses.append(clause)
    written = await _last_written(session, ids)
    checks = select(CheckRow.job_id, CheckRow.status, CheckRow.required, CheckRow.clause_id)
    for job_id, status, required, clause_id, *run in await session.execute(
        checks.add_columns(CheckRow.deliverable_id, CheckRow.ran_at).where(CheckRow.job_id.in_(ids))
    ):
        tally = tallies[job_id]
        tally.failed_checks += status == CheckStatus.FAILED
        if clause_id and required:
            overtaken = status == CheckStatus.PASSED and _is_overtaken(written[job_id], *run)
            tally.by_clause[clause_id].append(CheckStatus.STALE if overtaken else status)
    for deliverable in await present_in(session, ids):
        tallies[deliverable.job_id].kinds.append(deliverable.kind)
    for job_id, count in await _open_decisions(session, ids):
        tallies[job_id].needs += count
    for budget in await session.scalars(select(JobBudgetRow).where(JobBudgetRow.job_id.in_(ids))):
        tallies[budget.job_id].spent = budget.spent_usd
    for job_id, gaps in await _gaps(session, ids):
        tallies[job_id].gaps = gaps
    for job_id, left in (await still_open(session, JobRow.id.in_(ids))).items():
        tallies[job_id].left = left
    return [_card(job, tallies[job.id], settings) for job in jobs]


def _card(job: JobRow, tally: _Tally, settings: Settings) -> JobCard:
    final = is_final(job)
    required = [clause for clause in tally.clauses if clause.active and clause.required]
    limits = _limits(job, tally, settings)
    return JobCard(
        id=job.id,
        title=job.title,
        request=cut(job.request, _LONGEST_REQUEST),
        mode=job.mode,
        phase=job.phase,
        status=job.status,
        activity="" if final else job.activity,
        headline=job.headline,
        model=job.model,
        requested_by=job.requested_by,
        created_at=job.created_at,
        updated_at=job.updated_at,
        finished_at=job.finished_at,
        clauses_met=sum(_is_met(tally.by_clause[clause.id]) for clause in required),
        clauses_total=len(required),
        gaps=tally.gaps if final else 0,
        needs=len(tally.left.asks) if final else tally.needs,
        not_ready=_names(tally.left, unchecked=False),
        not_checked=_names(tally.left, unchecked=True),
        spent_usd=tally.spent,
        limit_usd=limits.budget_usd,
        nothing_new_since=job.stall["since"] if job.stall and not final else None,
        failed_checks=tally.failed_checks,
        deadline_at=limits.deadline_at,
        standing_id=job.standing_id,
        deliverable_kinds=list(dict.fromkeys(tally.kinds)),
        round=job.round,
    )


def _names(left: Digest, *, unchecked: bool) -> list[str]:
    names = [n for each in left.still_to_do if each.unchecked == unchecked for n in each.names]
    return list(dict.fromkeys(names))


def _limits(job: JobRow, tally: _Tally, settings: Settings) -> EffectiveLimits:
    withdrawn = {clause.id for clause in tally.clauses if not clause.active}
    return limits_of(job, settings, withdrawn)


async def _last_written(
    session: AsyncSession, ids: Sequence[str]
) -> dict[str, dict[str, datetime]]:
    """For each job, when the newest version of each of its deliverables was written."""
    query = (
        select(DeliverableRow.job_id, DeliverableRow.id, func.max(DeliverableVersionRow.created_at))
        .join(DeliverableVersionRow, DeliverableVersionRow.deliverable_id == DeliverableRow.id)
        .where(DeliverableRow.job_id.in_(ids))
        .group_by(DeliverableRow.job_id, DeliverableRow.id)
    )
    written: dict[str, dict[str, datetime]] = defaultdict(dict)
    for job_id, deliverable_id, at in await session.execute(query):
        written[job_id][deliverable_id] = at
    return written


def _is_overtaken(
    written: dict[str, datetime], deliverable_id: str | None, ran_at: datetime | None
) -> bool:
    """Whether what a check looked at was written anew afterwards.

    `Checks` marks such a check as stale when it next plans. Until then the card would show more
    lines met than there are.
    """
    if ran_at is None:
        return False
    about = [written.get(deliverable_id)] if deliverable_id else written.values()
    return any(at is not None and ran_at < at for at in about)


def _is_met(checks: Sequence[CheckStatus]) -> bool:
    """A line nobody has checked is not met, however good the work looks."""
    return bool(checks) and all(status in _CLOSED for status in checks)


async def _open_decisions(session: AsyncSession, ids: Sequence[str]) -> list[tuple[str, int]]:
    questions = (
        select(QuestionRow.job_id, func.count())
        .where(
            QuestionRow.job_id.in_(ids),
            QuestionRow.asked,
            QuestionRow.answer.is_(None),
            QuestionRow.replaced_by.is_(None),
        )
        .group_by(QuestionRow.job_id)
    )
    approvals = (
        select(ActionRow.job_id, func.count())
        .join(JobRow, JobRow.id == ActionRow.job_id)
        .where(ActionRow.job_id.in_(ids), is_put_to_a_person())
        .group_by(ActionRow.job_id)
    )
    rows = (await session.execute(questions.union_all(approvals))).all()
    return [(job_id, count) for job_id, count in rows]


async def _gaps(session: AsyncSession, ids: Sequence[str]) -> list[tuple[str, int]]:
    """How many gaps each job's latest outcome has."""
    query = (
        select(OutcomeRow.job_id, func.jsonb_array_length(OutcomeRow.gaps))
        .where(OutcomeRow.job_id.in_(ids))
        .ext(distinct_on(OutcomeRow.job_id))
        .order_by(OutcomeRow.job_id, OutcomeRow.round.desc(), OutcomeRow.decided_at.desc())
    )
    return [(job_id, count) for job_id, count in await session.execute(query)]
