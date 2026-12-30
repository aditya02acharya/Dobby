"""Starts standing work when it is due, and reports what the runs found.

After the laptop slept, everything that is overdue runs at most once: the next time is always
counted from now and never from the time that was missed.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import distinct_on

from dobby.contract import Trigger, TriggerKind
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError, Unavailable
from dobby.store.session import Database
from dobby.store.tables import StandingWorkRow, TriggerDeliveryRow

from .ending import Endings
from .reports import RunReports
from .runs import ORDERED_BY_HAND, Occasion, Runs
from .schedule import next_run
from .watching import PageWatch

log = logging.getLogger(__name__)

_LATE = timedelta(minutes=5)  # more than this after its time, a run was missed
_PAGES_AT_ONCE = 5
_DELIVERIES_KEPT = timedelta(days=90)


class Scheduler:
    def __init__(
        self,
        database: Database,
        clock: Clock,
        runs: Runs,
        watch: PageWatch,
        reports: RunReports,
        endings: Endings,
    ) -> None:
        self._database = database
        self._clock = clock
        self._runs = runs
        self._watch = watch
        self._reports = reports
        self._endings = endings

    async def run_due(self) -> int:
        """Finish what ended, start what is due, and return how many jobs were started.

        The worker calls this every few seconds. It is safe to call from several workers at once.
        Trouble with one piece of standing work does not hold up the others.
        """
        for delivery_id in await self._reports.waiting():
            await self._alone(delivery_id, lambda key=delivery_id: self._report(key))
        now = self._clock.now()
        for row in await self._overdue_ends(now):
            await self._alone(row.id, lambda row=row: self._end(row.id, now))
        started = 0
        watched = []
        for row in await self._due(now):
            if row.trigger["kind"] == TriggerKind.PAGE_CHANGE:
                watched.append(row)
            else:
                started += await self._alone(row.id, lambda row=row: self._start_due(row, now))
        for row, delivery in await self._delivered():
            occasion = Occasion(delivery.delivery_key, delivery.payload)
            started += await self._alone(row.id, lambda r=row, o=occasion: self._start(r, o))
        return started + await self._look_at_pages(watched)

    async def forget_old_deliveries(self) -> None:
        """Housekeeping, for once a day. Until then, a repeated delivery starts nothing."""
        cutoff = self._clock.now() - _DELIVERIES_KEPT
        async with self._database.session() as session:
            await session.execute(
                delete(TriggerDeliveryRow).where(
                    TriggerDeliveryRow.at < cutoff,
                    or_(
                        TriggerDeliveryRow.reported_at.is_not(None),
                        TriggerDeliveryRow.started_at.is_(None),  # its work ended before its turn
                    ),
                )
            )

    async def _alone(self, about: str, step: Callable[[], Awaitable[int]]) -> int:
        try:
            return await step()
        except Exception:
            log.exception("Standing work could not be dealt with", extra={"about": about})
            return 0

    # --- What there is to do ------------------------------------------------------

    async def _overdue_ends(self, now: datetime) -> list[StandingWorkRow]:
        query = select(StandingWorkRow).where(
            StandingWorkRow.active, StandingWorkRow.ends_at <= now
        )
        async with self._database.session() as session:
            return list(await session.scalars(query))

    async def _due(self, now: datetime) -> list[StandingWorkRow]:
        query = (
            select(StandingWorkRow)
            .where(StandingWorkRow.active, StandingWorkRow.next_run_at <= now)
            .where(or_(StandingWorkRow.ends_at.is_(None), StandingWorkRow.ends_at > now))
            .order_by(StandingWorkRow.next_run_at)
        )
        async with self._database.session() as session:
            return list(await session.scalars(query))

    async def _delivered(self) -> list[tuple[StandingWorkRow, TriggerDeliveryRow]]:
        """What waits to run next, for each piece of work: what a person asked for, also when it is
        paused, and then the oldest webhook delivery. They run in turn."""
        delivery = TriggerDeliveryRow
        query = (
            select(StandingWorkRow, delivery)
            .join(delivery, delivery.standing_id == StandingWorkRow.id)
            .where(or_(StandingWorkRow.active, ORDERED_BY_HAND), delivery.started_at.is_(None))
            .ext(distinct_on(delivery.standing_id))
            .order_by(delivery.standing_id, ORDERED_BY_HAND.desc(), delivery.at, delivery.id)
        )
        async with self._database.session() as session:
            return [(row, waiting) for row, waiting in await session.execute(query)]

    # --- Doing it -------------------------------------------------------------------

    async def _report(self, delivery_id: str) -> int:
        await self._reports.report(delivery_id)
        return 0

    async def _end(self, standing_id: str, now: datetime) -> int:
        async with self._database.session() as session:
            row = await session.get(StandingWorkRow, standing_id, with_for_update=True)
            if row and row.active and row.ends_at and row.ends_at <= now:
                await self._endings.end(session, row, "It has reached its end date.")
        return 0

    async def _look_at_pages(self, rows: Sequence[StandingWorkRow]) -> int:
        """Last and several at once, because a slow site takes its time over each."""
        places = asyncio.Semaphore(_PAGES_AT_ONCE)

        async def look(row: StandingWorkRow) -> int:
            async with places:
                occasion = await self._watch.look(row)
                return await self._start(row, occasion) if occasion else 0

        looks = (self._alone(row.id, lambda row=row: look(row)) for row in rows)
        return sum(await asyncio.gather(*looks))

    async def _start_due(self, row: StandingWorkRow, now: datetime) -> int:
        if row.next_run_at is None:
            return 0
        if now - row.next_run_at > _LATE and not row.run_if_missed:
            await self._skip(row.id, row.next_run_at)
            return 0
        return await self._start(row, Occasion(f"at:{row.next_run_at.isoformat()}"))

    async def _start(self, row: StandingWorkRow, occasion: Occasion) -> int:
        try:
            return int(await self._runs.start(row, occasion) is not None)
        except Unavailable:
            raise  # nothing is wrong with the work itself, so it is tried again soon
        except DobbyError as error:
            async with self._database.session() as session:
                current = await session.get(StandingWorkRow, row.id, with_for_update=True)
                if occasion.by_hand:  # it is told once, and not tried again
                    used = TriggerDeliveryRow.delivery_key == occasion.key
                    await session.execute(delete(TriggerDeliveryRow).where(used))
                if current is not None and (current.active or occasion.by_hand):
                    await self._endings.pause(session, current, error.message, self._clock.now())
            return 0

    async def _skip(self, standing_id: str, due: datetime) -> None:
        """Leave out a run that was missed, because its person wants only runs on time."""
        async with self._database.session() as session:
            row = await session.get(StandingWorkRow, standing_id, with_for_update=True)
            if row is None or row.next_run_at != due or not row.active:
                return
            trigger = Trigger.model_validate(row.trigger)
            if trigger.kind == TriggerKind.ONCE:
                await self._endings.end(
                    session, row, "Its time passed while Dobby was not running, so it did not run."
                )
            else:
                row.next_run_at = next_run(trigger, self._clock.now())
