"""What a job goes by of the sentences that are kept: one way in, and each seen where it works.

Triage reads them once, numbered, and names those that fit. Their words are copied by code. What a
result should be like becomes a line of the brief; a way of working is told to whoever leads the
work. A short answer has no brief, so there everything goes beside the question.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import DeliverableKind, KeptAbout, KeptUsed, Person
from dobby.core.clock import Clock
from dobby.core.errors import NotFound
from dobby.organisation.access import Authority, require_job
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, KeptRow, KeptUseRow

from .kept import KeptSentences


@dataclass(frozen=True)
class Choice:
    id: str
    text: str
    kinds: frozenset[str]
    is_everybodys: bool

    def fits(self, kinds: Collection[DeliverableKind]) -> bool:
        """One kept for pages is offered for every kind, because a page can be any of them."""
        for_any = not self.kinds or DeliverableKind.INTERACTIVE in self.kinds
        return for_any or not self.kinds.isdisjoint(kinds)

    @property
    def line(self) -> str:
        whose = "Everybody's" if self.is_everybodys else "Theirs"
        # Triage no longer knows that kind by its name.
        named = {"a page to use" if k == DeliverableKind.INTERACTIVE else k for k in self.kinds}
        only = f", only for {' or '.join(sorted(named))}" if named else ""
        return f"{whose}{only}: {self.text}"


class KeptInJobs:
    def __init__(
        self, database: Database, events: EventLog, clock: Clock, kept: KeptSentences
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._kept = kept

    async def choices(self, job_id: str) -> list[Choice]:
        """Everybody's and those of whoever asked for the job, and nobody else's. Of each, the
        latest last."""
        in_force = await self._kept.in_force()
        async with self._database.session() as session:
            job = await session.get_one(JobRow, job_id)
            whose = KeptRow.person_id.is_(None)
            if job.requested_by_id is not None:
                whose |= KeptRow.person_id == job.requested_by_id
            rows = await session.scalars(
                select(KeptRow)
                .where(in_force, whose)
                .order_by(KeptRow.person_id.is_not(None), KeptRow.updated_at, KeptRow.id)
            )
            return [
                Choice(row.id, row.text, frozenset(row.kinds), row.person_id is None)
                for row in rows
            ]

    async def use(
        self, session: AsyncSession, job: JobRow, chosen: Sequence[Choice], *, has_brief: bool
    ) -> list[KeptUsed]:
        """Note that the job goes by these, and give back those that become lines of its brief.
        One that was forgotten since it was read is left out."""
        if not chosen:
            return []
        now = self._clock.now()
        query = select(KeptRow).where(KeptRow.id.in_([each.id for each in chosen]))
        lines, beside = [], []
        for row in await session.scalars(query.order_by(KeptRow.id).with_for_update()):
            row.last_used_at = now
            used = KeptUsed(id=row.id, text=row.text, by=row.by if row.person_id else "")
            is_line = has_brief and row.about == KeptAbout.RESULT
            (lines if is_line else beside).append(used)
        session.add_all(
            KeptUseRow(kept_id=each.id, job_id=job.id, text=each.text, by=each.by, at=now)
            for each in beside
        )
        return lines

    async def beside(self, job_id: str) -> list[str]:
        """What the agent that leads a job is told of it, in the words it was first given."""
        async with self._database.session() as session:
            return [each.text for each in await used_in(session, job_id)]

    async def drop(self, job_id: str, kept_id: str, person: Person) -> None:
        """Not in this job. Later ones go by it as before."""
        async with self._database.session() as session:
            await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            gone = await session.scalar(
                delete(KeptUseRow)
                .where(KeptUseRow.job_id == job_id, KeptUseRow.kept_id == kept_id)
                .returning(KeptUseRow.kept_id)
            )
            if gone is None:
                raise NotFound("The job no longer goes by this.")
            await self._events.append(session, job_id, "kept.dropped", {}, person.name)


async def used_in(session: AsyncSession, job_id: str) -> list[KeptUsed]:
    query = select(KeptUseRow).where(KeptUseRow.job_id == job_id).order_by(KeptUseRow.kept_id)
    return [
        KeptUsed(id=row.kept_id, text=row.text, by=row.by) for row in await session.scalars(query)
    ]
