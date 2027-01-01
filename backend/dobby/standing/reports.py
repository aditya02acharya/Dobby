"""What happens when a run has ended: comparing it, and noticing repeated failure."""

import asyncio
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import FINAL_STATUSES, EndedBy, JobStatus, NotifyWhen
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import (
    DeliverableRow,
    FactRow,
    JobRow,
    OutcomeRow,
    StandingWorkRow,
    TriggerDeliveryRow,
)

from .ending import Endings
from .results import Result, difference

_PROBLEMS = frozenset({JobStatus.PARTIAL, JobStatus.BLOCKED})
_FAILURES_IN_A_ROW = 3
NOTHING_NEW = "Nothing new."


class DeliverableTexts(Protocol):
    """`Deliverables`, as far as comparing results needs it."""

    async def text(self, job_id: str, deliverable_id: str) -> str: ...


class RunReports:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        deliverables: DeliverableTexts,
        endings: Endings,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._deliverables = deliverables
        self._endings = endings

    async def waiting(self) -> list[str]:
        """Runs that ended and that have not been compared yet, oldest first."""
        delivery = TriggerDeliveryRow
        query = (
            select(delivery.id)
            .join(JobRow, JobRow.id == delivery.job_id)
            .where(delivery.reported_at.is_(None), JobRow.status.in_(FINAL_STATUSES))
            .order_by(delivery.at)
        )
        async with self._database.session() as session:
            return list(await session.scalars(query))

    async def report(self, delivery_id: str) -> None:
        async with self._database.session() as session:
            delivery = await session.get_one(TriggerDeliveryRow, delivery_id)
            job = await session.get(JobRow, delivery.job_id) if delivery.job_id else None
            earlier = await _to_compare_with(session, delivery) if job else None
        if job is None:
            return
        news = await self._news(job, earlier)
        async with self._database.session() as session:
            row = await session.get(
                StandingWorkRow, delivery.standing_id, with_for_update={"key_share": True}
            )
            delivery = await session.get(TriggerDeliveryRow, delivery_id, with_for_update=True)
            if row is None or delivery is None or delivery.reported_at is not None:
                return  # another worker was quicker, or it was deleted meanwhile
            now = self._clock.now()
            delivery.reported_at = now
            row.last_change = news or NOTHING_NEW
            delivery.news = news
            delivery.told = _is_news(row.notify, job.status, news)
            if not await pause_if_it_keeps_failing(session, self._endings, row, job, now):
                await self._events.append(
                    session, None, "standing.changed", {"standing_id": row.id}
                )

    async def _news(self, job: JobRow, earlier: JobRow | None) -> str:
        """What this run found that the earlier one did not. "" when that is nothing."""
        if job.status == JobStatus.CANCELLED:
            return job.headline or "The run was cancelled."
        after = await self._result(job)
        if earlier is None:
            return after.headline or "The first result is ready."
        before = await self._result(earlier)
        return await asyncio.to_thread(difference, before, after)  # seconds, for long reports

    async def _result(self, job: JobRow) -> Result:
        zone = ZoneInfo((await self._preferences.get()).timezone)
        async with self._database.session() as session:
            facts = await session.scalars(select(FactRow).where(FactRow.job_id == job.id))
            values = {fact.key: f"{fact.value} {fact.unit}".strip() for fact in facts}
            ids = list(
                await session.scalars(
                    select(DeliverableRow.id)
                    .where(DeliverableRow.job_id == job.id, DeliverableRow.current_version > 0)
                    .order_by(DeliverableRow.created_at, DeliverableRow.id)
                )
            )
            headline = await session.scalar(
                select(OutcomeRow.headline)
                .where(OutcomeRow.job_id == job.id)
                .order_by(OutcomeRow.decided_at.desc())
                .limit(1)
            )
        texts = [await self._text(job.id, deliverable_id) for deliverable_id in ids]
        if job.status == JobStatus.BLOCKED:
            texts.append(job.headline)  # the reason is all there is to compare
        return Result(
            status=job.status,
            day=(job.finished_at or job.created_at).astimezone(zone).date(),
            headline=headline or job.headline,
            facts=values,
            texts=texts,
        )

    async def _text(self, job_id: str, deliverable_id: str) -> str:
        try:
            return await self._deliverables.text(job_id, deliverable_id)
        except DobbyError as error:
            return f"This file could not be read: {error.message}"


async def _to_compare_with(session: AsyncSession, delivery: TriggerDeliveryRow) -> JobRow | None:
    """The run people last heard about. One that was cancelled found nothing to compare with.

    Comparing with it, and not with the previous run, keeps small changes from adding up unnoticed.
    Someone who only hears about problems does not know that the last one went away, though. So
    when it did, there is nothing to compare with and the next problem is news.
    """
    row = TriggerDeliveryRow
    others = (row.standing_id == delivery.standing_id, row.id != delivery.id)
    previous = await session.scalar(
        select(JobRow)
        .join(row, row.job_id == JobRow.id)
        .where(*others, row.reported_at.is_not(None), JobRow.status != JobStatus.CANCELLED)
        .order_by(row.started_at.desc())
        .limit(1)
    )
    standing = await session.get(StandingWorkRow, delivery.standing_id)
    if standing is not None and standing.notify == NotifyWhen.ON_PROBLEM:
        return previous if previous and previous.status in _PROBLEMS else None
    told_id = await session.scalar(
        select(row.job_id).where(*others, row.told).order_by(row.started_at.desc()).limit(1)
    )
    told = await session.get(JobRow, told_id) if told_id else None
    # Its job may have been deleted since. Whatever ran after it found nothing new.
    return told or previous


def _is_news(notify: NotifyWhen, status: JobStatus, news: str) -> bool:
    match notify:
        case _ if status == JobStatus.CANCELLED:
            return False  # somebody here did that, and it is no result
        case NotifyWhen.ALWAYS:
            return True
        case NotifyWhen.ON_CHANGE:
            return bool(news)
        case NotifyWhen.ON_PROBLEM:
            return status in _PROBLEMS and bool(news)


async def pause_if_it_keeps_failing(
    session: AsyncSession, endings: Endings, row: StandingWorkRow, last: JobRow, at: datetime
) -> bool:
    """`last` is the run that ended last, which nobody has heard about before."""
    if not row.active or not (why := await _keeps_failing(session, row.id)):
        return False
    await endings.pause(session, row, f"{why} {last.headline}".strip(), at)
    return True


async def _keeps_failing(session: AsyncSession, standing_id: str) -> str:
    """What to say when the latest runs were all blocked, or waited for somebody until the next
    was due. One that a person cancelled is no failure. Empty as long as it is worth going on."""
    ended_by = (
        select(OutcomeRow.ended_by)
        .where(OutcomeRow.job_id == JobRow.id)
        .order_by(OutcomeRow.round.desc(), OutcomeRow.decided_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(JobRow.status, ended_by)
        .where(JobRow.standing_id == standing_id, JobRow.status.in_(FINAL_STATUSES))
        .order_by(JobRow.id.desc())
        .limit(_FAILURES_IN_A_ROW)
    )
    latest = [
        (status == JobStatus.BLOCKED, ended_by == EndedBy.NEXT_RUN)
        for status, ended_by in await session.execute(query)
    ]
    if len(latest) < _FAILURES_IN_A_ROW or not all(map(any, latest)):
        return ""
    if all(waited for _, waited in latest):
        return "Three runs in a row waited for somebody until the next one was due."
    return f"The last {_FAILURES_IN_A_ROW} runs ended without a usable result."
