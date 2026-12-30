"""Stopping standing work, with a reason people can read."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Role
from dobby.store.events import EventLog
from dobby.store.tables import PersonRow, StandingWorkRow

from .notices import Notices, still_here


class Endings:
    def __init__(self, events: EventLog, notices: Notices) -> None:
        self._events = events
        self._notices = notices

    async def end(self, session: AsyncSession, row: StandingWorkRow, reason: str) -> None:
        """It ran its course: nobody needs to act."""
        row.active, row.end_reason, row.next_run_at = False, reason, None
        await self._events.append(session, None, "standing.changed", {"standing_id": row.id})

    async def pause(
        self, session: AsyncSession, row: StandingWorkRow, reason: str, at: datetime
    ) -> None:
        """Something is wrong, so it stops until a person looks at it. They are told."""
        await self.end(session, row, f"Paused: {reason}")
        concerned = [person for person in (*row.recipients, row.created_by_id) if person]
        people = await still_here(session, concerned)
        if not people:  # they have all gone, so nobody would learn of it
            owners = select(PersonRow.id).where(PersonRow.role == Role.OWNER)
            people = set(await session.scalars(owners))
        await self._notices.tell(
            session,
            people,
            f"{row.title} is paused. {reason}",
            f"paused:{row.id}:{at.isoformat()}",
            at=at,
            standing_id=row.id,
        )
