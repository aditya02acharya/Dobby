"""What stands still until somebody acts. Worked out from the records each time, never stored."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.holding import is_put_to_a_person
from dobby.actions.records import view
from dobby.connections.attention import changed_tools
from dobby.contract import (
    FINAL_STATUSES,
    Act,
    Action,
    ActionStatus,
    Ask,
    Attention,
    JobStatus,
    Person,
    Phase,
    Question,
    Role,
    TypicalCost,
)
from dobby.core.characters import cut
from dobby.organisation.access import approvable_by, changeable_by
from dobby.standing.records import may_change, visible_to
from dobby.store.tables import (
    ActionRow,
    EventRow,
    JobRow,
    ModelRow,
    OutcomeRow,
    QuestionRow,
    StandingWorkRow,
    TriggerDeliveryRow,
)

from .asked import still_open

_DOBBY = "engine"  # who changed the status of a job, when it was no person
_PATIENCE = timedelta(minutes=30)  # with a model that does not answer
_NUMBERS = {3: "three", 4: "four", 5: "five", 6: "six"}
_LONGEST = 240  # characters of a question or its reason; the page of the job has all of it
_WAITS = {
    "limit": "Give it more, or let it finish?",
    "day_limit": (
        "Today's limit does not cover its next step. Allow more, or let it wait for tomorrow?"
    ),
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
            *await _results(session, person),
            *await _paused_work(session, person),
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
        is_put_to_a_person()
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
            if job.trouble_since > now - _PATIENCE:
                return ""
            return "outage" if job.trouble_with == "model" else "away"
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
    for_the_sandbox = []
    for job, actor, model in await session.execute(query):
        kind = needs_somebody(job, now, actor or _DOBBY)
        if kind not in _WAITS and kind not in ("fault", "outage", "away"):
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
        elif kind in ("outage", "away") and job.trouble_since:
            item.since = job.trouble_since
            since = _moment(job.trouble_since.astimezone(zone), now.astimezone(zone))
            item.text = f"{_who(job, model)} has not answered since {since}. Dobby goes on trying."
            if job.status == JobStatus.RUNNING:
                item.detail = ""  # it says what is being tried now
        (for_the_sandbox if kind == "away" and job.trouble_with == "sandbox" else found).append(
            item
        )
    return found + _as_one(for_the_sandbox)


def _as_one(waiting: list[Attention]) -> list[Attention]:
    """While the sandbox is down every job that needs it waits, and one thing has to be done about
    it. A model is another matter: each job can go on with a different one."""
    if len(waiting) < 2:
        return waiting
    first = min(waiting, key=lambda item: item.since)
    detail = f"{len(waiting)} jobs wait for it, and go on by themselves once it answers."
    shared = {"id": "sandbox", "job_id": None, "job_title": "", "detail": detail}
    return [first.model_copy(update=shared)]


def _who(job: JobRow, model: str | None) -> str:
    """What was down when the job last tried, or whichever model it asks at this point."""
    match job.trouble_with:
        case "sandbox":
            return "The sandbox"
        case "model" if job.phase == Phase.CHECK:
            return "The model that checks the work"
        case "model":
            return model or job.model
    return "Something that Dobby needs"


def _moment(at: datetime, now: datetime) -> str:
    return f"{at:%H:%M}" if at.date() == now.date() else f"{at:%-d %B, %H:%M}"


async def _results(session: AsyncSession, person: Person) -> list[Attention]:
    """Jobs that have ended and need somebody. An action of which nobody knows whether it happened
    stands on the desk by itself."""
    has_asks = JobRow.id.in_(  # in some round. `still_open` reads the last one
        select(OutcomeRow.job_id).where(func.jsonb_array_length(OutcomeRow.digest["asks"]) > 0)
    )
    may = changeable_by(person)
    asked = {
        job_id: [
            each
            for each in left.asks
            if not any(answer.act == Act.HAPPENED for answer in each.answers)
        ]
        for job_id, left in (await still_open(session, has_asks, may)).items()
    }
    ids = [job_id for job_id, asks in asked.items() if asks]
    return [
        Attention(
            id=f"{job.id}:result",
            kind="result",
            job_id=job.id,
            job_title=job.title,
            text=_needs(asked[job.id]),
            # "Can it stay like this?" says nothing without what was found.
            detail=cut(asked[job.id][0].look_for, _LONGEST) if len(asked[job.id]) == 1 else "",
            since=job.finished_at or job.updated_at,
        )
        for job in await session.scalars(select(JobRow).where(JobRow.id.in_(ids)))
    ]


def _needs(asked: Sequence[Ask]) -> str:
    """The title of the job stands beside it."""
    return cut(asked[0].text, _LONGEST) if len(asked) == 1 else f"{len(asked)} things need you."


async def _paused_work(session: AsyncSession, person: Person) -> list[Attention]:
    """Standing work that Dobby stopped, until somebody has looked at it."""
    delivery = TriggerDeliveryRow
    waiting = (
        select(func.count())
        .where(delivery.standing_id == StandingWorkRow.id, delivery.started_at.is_(None))
        .scalar_subquery()
    )
    query = select(StandingWorkRow, waiting).where(
        StandingWorkRow.paused_at.is_not(None), visible_to(person)
    )
    return [
        Attention(
            id=row.id,
            kind="standing",
            job_id=None,
            job_title=row.title,
            text=f"{row.title} was paused.",
            detail=row.end_reason.removeprefix("Paused: ") + _backlog(count),
            may_answer=may_change(row, person),
            since=row.paused_at or row.created_at,
        )
        for row, count in await session.execute(query)
    ]


def _backlog(count: int) -> str:
    """What turning the work on sets off, and costs."""
    if not count:
        return ""
    return f" {count} run{' waits' if count == 1 else 's wait'} for it to be turned on."


def _enough(typical: TypicalCost | None, limit: Decimal | None) -> Decimal | None:
    """What nine in ten jobs stayed under, if this job was given less than that."""
    if typical is None or limit is None or typical.high_usd <= limit:
        return None
    return typical.high_usd
