"""Looking at watched pages, and telling a change from a page that cannot be reached."""

from datetime import timedelta
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.limits import Layer, default_layer, narrow, organisation_layer
from dobby.contract import EffectiveLimits, Limits, Trigger
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import StandingWorkRow

from .ending import Endings
from .runs import Occasion, Runs
from .schedule import next_run

_MOST_FAILURES = 8
_LONGEST_PAUSE = timedelta(days=1)


class PageReader(Protocol):
    """`sources.Pages`, as far as watching needs it."""

    async def fingerprint(self, url: str, *, limits: EffectiveLimits) -> str: ...

    async def changes(self, before: str, after: str) -> str: ...


class PageWatch:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        pages: PageReader,
        runs: Runs,
        endings: Endings,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._pages = pages
        self._runs = runs
        self._endings = endings

    async def look(self, row: StandingWorkRow) -> Occasion | None:
        """An occasion to run when the page has changed since the last run about it."""
        if await self._runs.is_under_way(row.id) or not await self._claim(row):
            return None
        trigger = Trigger.model_validate(row.trigger)
        before, changes = row.last_fingerprint, ""
        try:
            found = await self._pages.fingerprint(trigger.url, limits=await self._limits(row))
            if before and found != before:
                changes = await self._pages.changes(before, found)
        except DobbyError as error:
            await self._not_reached(row.id, trigger, error.message)
            return None
        # The first look only says how the page is; from then on, a difference is a change.
        await self._reached(row.id, "" if before else found)
        if not changes:
            return None
        now = self._clock.now().isoformat()
        payload = {"page": trigger.url, "seen_at": now, "changes": changes}
        return Occasion(f"page:{now}", payload, page_fingerprint=found)

    async def _claim(self, row: StandingWorkRow) -> bool:
        """Move the next look ahead first, so that no other worker looks at the same time."""
        async with self._database.session() as session:
            current = await session.get(StandingWorkRow, row.id, with_for_update=True)
            if current is None or not current.active or current.next_run_at != row.next_run_at:
                return False
            trigger = Trigger.model_validate(current.trigger)
            current.next_run_at = next_run(trigger, self._clock.now())
            return True

    async def _limits(self, row: StandingWorkRow) -> EffectiveLimits:
        settings = await self._preferences.get()
        wanted = Limits.model_validate(row.limits)
        organisation = organisation_layer(settings.organisation)
        defaults = default_layer(settings.defaults, wanted)
        return narrow([organisation, defaults, Layer("job", wanted)])

    async def _reached(self, standing_id: str, first_fingerprint: str) -> None:
        async with self._database.session() as session:
            row = await session.get(StandingWorkRow, standing_id, with_for_update=True)
            if row is None:
                return
            if first_fingerprint:
                row.last_fingerprint = first_fingerprint
            if row.failures:
                row.failures, row.last_change = 0, "The page can be read again."
                await self._changed(session, standing_id)

    async def _not_reached(self, standing_id: str, trigger: Trigger, problem: str) -> None:
        """Not a change. Look again later and later, and tell people when it goes on for long."""
        async with self._database.session() as session:
            row = await session.get(StandingWorkRow, standing_id, with_for_update=True)
            if row is None or not row.active:
                return
            now = self._clock.now()
            row.failures += 1
            row.last_change = f"The page could not be read: {problem}"
            wait = timedelta(minutes=trigger.every_minutes) * 2**row.failures
            row.next_run_at = now + min(wait, max(_LONGEST_PAUSE, wait / 2**row.failures))
            if row.failures >= _MOST_FAILURES:
                reason = f"{trigger.url} could not be read {row.failures} times in a row. {problem}"
                await self._endings.pause(session, row, reason, now)
            else:
                await self._changed(session, standing_id)

    async def _changed(self, session: AsyncSession, standing_id: str) -> None:
        await self._events.append(session, None, "standing.changed", {"standing_id": standing_id})
