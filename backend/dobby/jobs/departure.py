"""What becomes of a person's work when they are removed, or may no longer do more than read.

The permission it ran on is gone, and with a removed person so is whoever would answer its
questions and read its result. So unfinished jobs are stopped and standing work is paused, unless
they are handed to somebody who takes them over. Finished jobs keep the name.
"""

from collections.abc import Sequence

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
        for job in await _unfinished(session, leaving):
            if successor is None:
                await self._stop(session, job, by)
            else:
                await self._hand_over(session, job, leaving, successor, by)
        for row in await _recurring(session, leaving):
            row.created_by_id = successor.id if successor else None
            # First, or the news of the pause would go to the one who leaves, and to nobody else.
            heirs = [successor.id] if successor else []
            others = [each for each in row.recipients if each != leaving.id]
            if len(others) < len(row.recipients):
                row.recipients = list(dict.fromkeys([*others, *heirs]))
            if successor is None and row.active:
                reason = f"{leaving.name}, who set it up, was removed."
                await self._endings.pause(session, row, reason, self._clock.now())
            else:
                await self._events.append(
                    session, None, "standing.changed", {"standing_id": row.id}, by.name
                )

    async def withdraw(self, session: AsyncSession, person: PersonRow, by: Person) -> None:
        """In the transaction that leaves `person` with nothing but reading."""
        for job in await _unfinished(session, person):
            await self._stop(session, job, by)
        reason = f"{person.name} may no longer start jobs."
        for row in await _recurring(session, person):
            if row.active:
                await self._endings.pause(session, row, reason, self._clock.now())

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


async def _unfinished(session: AsyncSession, person: PersonRow) -> Sequence[JobRow]:
    query = (
        select(JobRow)
        .where(JobRow.requested_by_id == person.id, JobRow.status.not_in(FINAL_STATUSES))
        .order_by(JobRow.id)  # always in the same order, so two removals cannot deadlock
        .with_for_update(of=JobRow, key_share=True)
    )
    return (await session.scalars(query)).all()


async def _recurring(session: AsyncSession, person: PersonRow) -> Sequence[StandingWorkRow]:
    query = select(StandingWorkRow).where(StandingWorkRow.created_by_id == person.id)
    return (await session.scalars(query.order_by(StandingWorkRow.id).with_for_update())).all()
