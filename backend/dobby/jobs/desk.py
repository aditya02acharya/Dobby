"""The first page: what needs this person, what is under way and what has ended."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    Desk,
    JobCard,
    JobStatus,
    Person,
    Settings,
)
from dobby.core.clock import Clock
from dobby.organisation.access import visible_to
from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import (
    DayBudgetRow,
    GatewayRow,
    JobRow,
    ModelRow,
    PersonRow,
    TriggerDeliveryRow,
    WorkerRow,
)
from dobby.system.alive import SILENT_AFTER

from .attention import attention
from .cards import cards
from .search import find_jobs
from .typical import typical_cost

_UNDER_WAY = tuple(status for status in JobStatus if status not in FINAL_STATUSES)
_MOST_RUNNING = 50
_MOST_FINISHED = 5


class Desks:
    def __init__(
        self,
        database: Database,
        clock: Clock,
        preferences: Preferences,
    ) -> None:
        self._database = database
        self._clock = clock
        self._preferences = preferences

    async def read(self, person: Person) -> Desk:
        now = self._clock.now()
        settings = await self._preferences.get()
        async with self._database.session() as session:
            seen_at = await session.scalar(
                select(PersonRow.desk_seen_at).where(PersonRow.id == person.id)
            )
            under_way = await find_jobs(session, person, statuses=_UNDER_WAY, limit=_MOST_RUNNING)
            ended = await _latest_ended(session, person)
            shown = await cards(session, [*under_way, *ended], settings)
            running, finished = shown[: len(under_way)], shown[len(under_way) :]
            typical = await typical_cost(session)
            budgets = {card.id: card.limit_usd for card in running}
            zone = _zone(settings)
            day = await session.get(DayBudgetRow, now.astimezone(zone).date())
            ready, demo = await _readiness(session, settings)
            return Desk(
                at=now,
                attention=await attention(session, person, now, typical, budgets, zone),
                running=running,
                finished=[_as_seen(card, seen_at) for card in finished],
                stopped_since=await _stopped_since(session, now),
                day_spent_usd=day.spent_usd + day.reserved_usd if day else 0,
                day_limit_usd=settings.organisation.max_day_usd,
                typical=typical,
                ready=ready,
                demo=demo,
            )

    async def seen(self, person: Person, up_to: datetime | None = None) -> None:
        """Jobs that end after `up_to` are unread.

        `up_to` is the moment the desk they looked at was read. Without it, whatever arrived
        between reading and marking would count as read without ever having been shown. It is
        never taken to be later than now, and never moves the mark back.
        """
        now = self._clock.now()
        moment = min(up_to, now) if up_to else now
        async with self._database.session() as session:
            await session.execute(
                update(PersonRow)
                .where(PersonRow.id == person.id)
                .values(
                    desk_seen_at=func.greatest(
                        func.coalesce(PersonRow.desk_seen_at, moment), moment
                    )
                )
            )


def _as_seen(card: JobCard, seen_at: datetime | None) -> JobCard:
    unread = card.finished_at is not None and (seen_at is None or card.finished_at > seen_at)
    return card.model_copy(update={"unread": unread})


def _zone(settings: Settings) -> ZoneInfo:
    return ZoneInfo(settings.timezone)


async def _stopped_since(session: AsyncSession, now: datetime) -> datetime | None:
    """Since when no worker has reported, although every worker does so every few seconds.

    One that was shut down properly leaves no report behind. Then it is the job that has waited
    longest for one that says since when, and without such a job nobody misses it.
    """
    since = await session.scalar(select(func.max(WorkerRow.seen_at)))
    if since is None:
        waits = JobRow.status.in_((JobStatus.QUEUED, JobStatus.RUNNING))
        due = or_(JobRow.wake_at.is_(None), JobRow.wake_at <= now)
        since = await session.scalar(select(func.min(JobRow.updated_at)).where(waits, due))
    return since if since is not None and now - since > SILENT_AFTER else None


async def _latest_ended(session: AsyncSession, person: Person) -> list[JobRow]:
    """Without the runs of standing work whose result was no news."""
    delivery = TriggerDeliveryRow
    no_news = exists().where(delivery.job_id == JobRow.id, ~delivery.told)
    query = (
        select(JobRow)
        .where(JobRow.status.in_(FINAL_STATUSES), visible_to(person), ~no_news)
        .order_by(JobRow.finished_at.desc(), JobRow.id.desc())
        .limit(_MOST_FINISHED)
    )
    return list(await session.scalars(query))


async def _readiness(session: AsyncSession, settings: Settings) -> tuple[bool, bool]:
    """Whether a job could start now, and whether its model only plays a part."""
    query = (
        select(GatewayRow.is_demo)
        .join(ModelRow, ModelRow.gateway_id == GatewayRow.id)
        .where(ModelRow.ref == settings.default_model, ModelRow.enabled)
    )
    demo = await session.scalar(query)
    return demo is not None, bool(demo)
