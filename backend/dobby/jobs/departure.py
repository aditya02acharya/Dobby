"""What becomes of a person's work when they are removed.

Nobody is left to answer its questions, approve its actions or read its result, and the
permission it ran on has gone with them. So unfinished jobs are stopped and standing work is
paused, unless they are handed to somebody who takes them over. Finished jobs keep the name.
"""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    CommandCreate,
    CommandKind,
    CommandStatus,
    CommandTiming,
    Person,
)
from dobby.core.clock import Clock
from dobby.standing.ending import Endings
from dobby.store.events import EventLog
from dobby.store.tables import (
    CommandRow,
    DecisionRow,
    JobGrantRow,
    JobRow,
    PersonRow,
    StandingWorkRow,
)

from .commands import Commands


class Departures:
    def __init__(
        self, events: EventLog, clock: Clock, commands: Commands, endings: Endings
    ) -> None:
        self._events = events
        self._clock = clock
        self._commands = commands
        self._endings = endings

    async def settle(
        self, session: AsyncSession, leaving: PersonRow, successor: PersonRow | None, by: Person
    ) -> None:
        """In the transaction that removes `leaving`, before they are gone."""
        unfinished = (
            select(JobRow)
            .where(JobRow.requested_by_id == leaving.id, JobRow.status.not_in(FINAL_STATUSES))
            .order_by(JobRow.id)  # always in the same order, so two removals cannot deadlock
            .with_for_update(of=JobRow, key_share=True)
        )
        for job in await session.scalars(unfinished):
            if successor is None:
                await self._stop(session, job, by)
            else:
                await self._hand_over(session, job, leaving, successor, by)
        recurring = select(StandingWorkRow).where(StandingWorkRow.created_by_id == leaving.id)
        for row in await session.scalars(recurring.with_for_update()):
            row.created_by_id = successor.id if successor else None
            if successor is None and row.active:
                reason = f"{leaving.name}, who set it up, was removed."
                await self._endings.pause(session, row, reason, self._clock.now())
            else:
                await self._events.append(
                    session, None, "standing.changed", {"standing_id": row.id}, by.name
                )

    async def _stop(self, session: AsyncSession, job: JobRow, by: Person) -> None:
        cancelling = select(CommandRow.id).where(
            CommandRow.job_id == job.id,
            CommandRow.kind == CommandKind.CANCEL,
            CommandRow.status == CommandStatus.RECEIVED,
        )
        if await session.scalar(cancelling) is None:
            stop = CommandCreate(kind=CommandKind.CANCEL, timing=CommandTiming.NOW)
            await self._commands.send_within(session, job, stop, by)

    async def _hand_over(
        self,
        session: AsyncSession,
        job: JobRow,
        leaving: PersonRow,
        successor: PersonRow,
        by: Person,
    ) -> None:
        job.requested_by, job.requested_by_id = successor.name, successor.id
        job.idempotency_key = None  # it was the other person's, and may clash with one of theirs
        job.updated_at = self._clock.now()
        await session.execute(
            delete(JobGrantRow).where(
                JobGrantRow.job_id == job.id, JobGrantRow.person_id == successor.id
            )
        )
        session.add(
            DecisionRow(
                job_id=job.id,
                text=f"{successor.name} took this job over from {leaving.name}.",
                rationale=f"{leaving.name} was removed.",
                by=by.name,
                at=job.updated_at,
            )
        )
        await self._events.append(session, job.id, "limits.changed", {"part": "people"}, by.name)
