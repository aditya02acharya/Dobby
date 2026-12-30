"""What stands still until somebody acts. Worked out from the records each time, never stored."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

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
    Phase,
    Question,
    Role,
    TypicalCost,
)
from dobby.organisation.access import approvable_by, changeable_by
from dobby.standing.records import may_change, visible_to
from dobby.store.tables import (
    ActionRow,
    EventRow,
    JobRow,
    MemoryRow,
    ModelRow,
    QuestionRow,
    StandingWorkRow,
    TrialRow,
)

_DECIDE_LESSONS = frozenset({Role.OWNER, Role.APPROVER})
_DOBBY = "engine"  # who changed the status of a job, when it was no person
_PATIENCE = timedelta(minutes=30)  # with a model that does not answer
_NUMBERS = {3: "three", 4: "four", 5: "five", 6: "six"}
_WAITS = {
    "limit": "Give it more, or let it finish?",
    "day_limit": "It waits for tomorrow, or until an owner raises the limit of the day.",
    "model": "Which model should go on with it?",
}


async def attention(
    session: AsyncSession,
    person: Person,
    at: datetime,
    typical: TypicalCost | None,
    budgets: dict[str, Decimal | None],
    zone: ZoneInfo,
) -> list[Attention]:
    """`budgets` has the limit of each job under way, to suggest one that is higher."""
    return in_order(
        [
            *await _questions(session, person),
            *await _actions(session, person, at),
            *await _standing_still(session, person, at, typical, budgets, zone),
            *await _paused_work(session, person),
            *await _lessons(session, person),
            *(await changed_tools(session) if person.role == Role.OWNER else []),
        ]
    )


def in_order(items: Sequence[Attention]) -> list[Attention]:
    """What has waited longest comes first."""
    return sorted(items, key=lambda item: (item.since, item.id))


async def _questions(session: AsyncSession, person: Person) -> list[Attention]:
    """Those that were put to a person. What was only noted stands in the job and its result."""
    query = (
        select(QuestionRow, JobRow)
        .join(JobRow, JobRow.id == QuestionRow.job_id)
        .where(
            QuestionRow.answer.is_(None),
            QuestionRow.replaced_by.is_(None),
            QuestionRow.asked,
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
    return [_action(row, job, await view(session, row, at)) for row, job in found]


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
        since=(row.finished_at or row.started_at or row.proposed_at)
        if unknown
        else row.proposed_at,
        action=action,
    )


def needs_somebody(job: JobRow, now: datetime, moved_by: str = _DOBBY) -> str:
    """What a job waits for that does not move, and will not by itself. Empty when it does, when
    it has ended, and when a person wanted it to stand still. `moved_by` is who gave it the status
    it has."""
    match job.status:
        case JobStatus.WAITING:
            return job.waiting_for
        case JobStatus.PAUSED:
            return "fault" if moved_by == _DOBBY else ""
        case JobStatus.QUEUED | JobStatus.RUNNING if job.outages and job.trouble_since:
            return "outage" if job.trouble_since <= now - _PATIENCE else ""
    return ""


async def _standing_still(
    session: AsyncSession,
    person: Person,
    now: datetime,
    typical: TypicalCost | None,
    budgets: dict[str, Decimal | None],
    zone: ZoneInfo,
) -> list[Attention]:
    """Jobs as a whole. A question and an approval stand on the desk themselves."""
    moved_by = (
        select(EventRow.actor)
        .where(EventRow.job_id == JobRow.id, EventRow.type == "job.status")
        .order_by(EventRow.seq.desc())
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(JobRow, moved_by, ModelRow.name)
        .outerjoin(ModelRow, ModelRow.ref == JobRow.model)
        .where(
            changeable_by(person),
            or_(
                (JobRow.status == JobStatus.WAITING) & JobRow.waiting_for.in_(_WAITS),
                JobRow.status == JobStatus.PAUSED,
                JobRow.status.not_in(FINAL_STATUSES) & JobRow.trouble_since.is_not(None),
            ),
        )
    )
    found = []
    for job, actor, model in await session.execute(query):
        kind = needs_somebody(job, now, actor or _DOBBY)
        if kind not in _WAITS and kind not in ("fault", "outage"):
            continue
        item = Attention(
            id=f"{job.id}:{kind}",
            kind=kind,
            job_id=job.id,
            job_title=job.title,
            text=_WAITS.get(kind, ""),
            detail=job.activity,  # the reason, as the engine gave it
            since=job.clock_since or job.updated_at,
        )
        if kind == "limit":
            item.suggested_limit_usd = _enough(typical, budgets.get(job.id))
        elif kind == "fault":
            count = _NUMBERS.get(job.failures, str(job.failures))
            item.text = f"Dobby stopped this job after {count} faults."
        elif kind == "outage" and job.trouble_since:
            item.since = job.trouble_since
            since = _moment(job.trouble_since.astimezone(zone), now.astimezone(zone))
            item.text = f"{_who(job, model)} has not answered since {since}. Dobby goes on trying."
            if job.status == JobStatus.RUNNING:
                item.detail = ""  # it says what is being tried now
        found.append(item)
    return found


def _who(job: JobRow, model: str | None) -> str:
    """Whichever model the job asks at this point. A check may as well miss the sandbox, and only
    the reason beside it says which of them it was."""
    if job.phase == Phase.CHECK:
        return "Something that the checks need"
    return model or job.model


def _moment(at: datetime, now: datetime) -> str:
    return f"{at:%H:%M}" if at.date() == now.date() else f"{at:%-d %B, %H:%M}"


async def _paused_work(session: AsyncSession, person: Person) -> list[Attention]:
    """Standing work that Dobby stopped, until somebody has looked at it."""
    query = select(StandingWorkRow).where(
        StandingWorkRow.paused_at.is_not(None), visible_to(person)
    )
    return [
        Attention(
            id=row.id,
            kind="standing",
            job_id=None,
            job_title=row.title,
            text=f"{row.title} was paused.",
            detail=row.end_reason.removeprefix("Paused: "),
            may_answer=may_change(row, person),
            since=row.paused_at or row.created_at,
        )
        for row in await session.scalars(query)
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
            since=finished_at or memory.updated_at,
        )
        for memory, title, finished_at in await session.execute(query)
    ]
