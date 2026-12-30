"""What only this person can decide. Worked out from the records each time, and never stored."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.records import view
from dobby.connections.attention import changed_tools
from dobby.contract import (
    FINAL_STATUSES,
    Action,
    ActionStatus,
    Attention,
    JobStatus,
    MemoryKind,
    MemoryStatus,
    Person,
    Question,
    Role,
    TypicalCost,
)
from dobby.organisation.access import approvable_by, changeable_by
from dobby.store.tables import ActionRow, JobRow, MemoryRow, QuestionRow, TrialRow

_DECIDE_LESSONS = frozenset({Role.OWNER, Role.APPROVER})
_WAITS = {
    "limit": "It has reached a limit and waits for you.",
    "day_limit": "Today's limit for all jobs is reached. It goes on tomorrow, or when an owner "
    "raises that limit.",
    "model": "It needs your word before it goes on with another model.",
}


async def attention(
    session: AsyncSession,
    person: Person,
    at: datetime,
    typical: TypicalCost | None,
    budgets: dict[str, Decimal | None],
) -> list[Attention]:
    """`budgets` has the limit of each job under way, to suggest one that is higher."""
    return in_order(
        [
            *await _questions(session, person),
            *await _actions(session, person, at),
            *await _waiting(session, person, typical, budgets),
            *await _lessons(session, person),
            *(await changed_tools(session) if person.role == Role.OWNER else []),
        ]
    )


def in_order(items: Sequence[Attention]) -> list[Attention]:
    """What holds work up comes first, and of that the oldest."""
    return sorted(items, key=lambda item: (not item.blocking, item.since, item.id))


async def _questions(session: AsyncSession, person: Person) -> list[Attention]:
    query = (
        select(QuestionRow, JobRow)
        .join(JobRow, JobRow.id == QuestionRow.job_id)
        .where(
            QuestionRow.answer.is_(None),
            JobRow.status.not_in(FINAL_STATUSES),
            changeable_by(person),
        )
    )
    return [
        Attention(
            id=question.id,
            kind="question",
            job_id=job.id,
            job_title=job.title,
            text=question.text,
            detail=question.why,
            blocking=question.blocking,
            since=question.asked_at,
            question=Question.model_validate(question),
        )
        for question, job in await session.execute(query)
    ]


async def _actions(session: AsyncSession, person: Person, at: datetime) -> list[Attention]:
    """Approvals, and actions of which nobody knows whether they happened, even in ended jobs."""
    undecided = (
        (ActionRow.status == ActionStatus.PROPOSED)
        & or_(ActionRow.expires_at.is_(None), ActionRow.expires_at > at)
        & JobRow.status.not_in(FINAL_STATUSES)
        & approvable_by(person)
    )
    unknown = (ActionRow.status == ActionStatus.UNKNOWN) & or_(
        changeable_by(person), approvable_by(person)
    )
    query = (
        select(ActionRow, JobRow)
        .join(JobRow, JobRow.id == ActionRow.job_id)
        .where(or_(undecided, unknown))
    )
    found = (await session.execute(query)).all()
    # `view` reads what the job has seen by now, which decides how careful the person must be.
    return [_action(row, job, await view(session, row)) for row, job in found]


def _action(row: ActionRow, job: JobRow, action: Action) -> Attention:
    unknown = row.status == ActionStatus.UNKNOWN
    asked = f'Did "{row.title}" happen? It may or may not have.'
    return Attention(
        id=row.id,
        kind="unknown_action" if unknown else "approval",
        job_id=job.id,
        job_title=job.title,
        text=asked if unknown else row.title,
        detail=row.receipt if unknown else row.reason,
        blocking=job.waiting_for == "approval",
        since=(row.finished_at or row.started_at or row.proposed_at)
        if unknown
        else row.proposed_at,
        action=action,
    )


async def _waiting(
    session: AsyncSession,
    person: Person,
    typical: TypicalCost | None,
    budgets: dict[str, Decimal | None],
) -> list[Attention]:
    query = select(JobRow).where(
        JobRow.status == JobStatus.WAITING,
        JobRow.waiting_for.in_(_WAITS),
        changeable_by(person),
    )
    return [
        Attention(
            id=f"{job.id}:{job.waiting_for}",
            kind=job.waiting_for,
            job_id=job.id,
            job_title=job.title,
            text=_WAITS[job.waiting_for],
            detail=job.activity,
            blocking=True,
            since=job.clock_since or job.updated_at,
            suggested_limit_usd=_enough(typical, budgets.get(job.id))
            if job.waiting_for == "limit"
            else None,
        )
        for job in await session.scalars(query)
    ]


def _enough(typical: TypicalCost | None, limit: Decimal | None) -> Decimal | None:
    """What nine in ten jobs stayed under, if this job was given less than that."""
    if typical is None or limit is None or typical.high_usd <= limit:
        return None
    return typical.high_usd


async def _lessons(session: AsyncSession, person: Person) -> list[Attention]:
    """Lessons that proved better on unfamiliar tasks and wait for someone to put them in use."""
    if person.role not in _DECIDE_LESSONS:
        return []
    latest = (
        select(TrialRow.subject, TrialRow.conclusion, TrialRow.finished_at)
        .where(TrialRow.status == "done")
        .ext(distinct_on(TrialRow.subject))
        .order_by(TrialRow.subject, TrialRow.at.desc())
        .subquery()
    )
    query = (
        select(MemoryRow, JobRow.title, latest.c.finished_at)
        .join(latest, latest.c.subject == MemoryRow.id)
        .outerjoin(JobRow, JobRow.id == MemoryRow.job_id)
        .where(
            MemoryRow.kind == MemoryKind.METHOD,
            MemoryRow.status == MemoryStatus.CANDIDATE,
            latest.c.conclusion == "better",
        )
    )
    return [
        Attention(
            id=memory.id,
            kind="lesson",
            job_id=memory.job_id,
            job_title=title or "",
            text=memory.text,
            detail="It did better on unfamiliar tasks. Use it from now on?",
            blocking=False,
            since=finished_at or memory.updated_at,
        )
        for memory, title, finished_at in await session.execute(query)
    ]
