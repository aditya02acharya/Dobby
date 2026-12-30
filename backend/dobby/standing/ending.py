"""Stopping standing work, with a reason people can read."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.store.events import EventLog
from dobby.store.tables import StandingWorkRow


class Endings:
    def __init__(self, events: EventLog) -> None:
        self._events = events

    async def end(self, session: AsyncSession, row: StandingWorkRow, reason: str) -> None:
        """It ran its course: nobody needs to act."""
        row.active, row.end_reason, row.next_run_at = False, reason, None
        await self._events.append(session, None, "standing.changed", {"standing_id": row.id})

    async def pause(
        self, session: AsyncSession, row: StandingWorkRow, reason: str, at: datetime
    ) -> None:
        """Something is wrong, so it stops until a person looks at it. The desk says so."""
        await self.end(session, row, f"Paused: {reason}")
        row.paused_at = at
