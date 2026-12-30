"""Telling people, each piece of news once."""

from collections.abc import Collection
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.core.ids import new_id
from dobby.store.events import EventLog
from dobby.store.tables import NoticeRow, PersonRow


class Notices:
    def __init__(self, events: EventLog) -> None:
        self._events = events

    async def tell(
        self,
        session: AsyncSession,
        people: Collection[str],
        text: str,
        key: str,
        *,
        at: datetime,
        standing_id: str | None = None,
        job_id: str | None = None,
    ) -> int:
        """Give each person a notice. One they already have under the same `key` is not repeated."""
        notices = [
            {
                "id": new_id("ntc"),
                "person_id": person_id,
                "job_id": job_id,
                "standing_id": standing_id,
                "text": text,
                "dedupe_key": key,
                "at": at,
            }
            for person_id in sorted(await still_here(session, people))
        ]
        if not notices:
            return 0
        added = await session.scalars(
            insert(NoticeRow).values(notices).on_conflict_do_nothing().returning(NoticeRow.id)
        )
        count = len(added.all())
        if count:
            # With the job, so that only people who may see it learn that there is news.
            await self._events.append(session, job_id, "notice", {"standing_id": standing_id})
        return count


async def still_here(session: AsyncSession, people: Collection[str]) -> set[str]:
    """Those of them who have not been removed since."""
    return set(await session.scalars(select(PersonRow.id).where(PersonRow.id.in_(people))))
