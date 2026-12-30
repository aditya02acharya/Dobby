"""Everything remembered, under the control of the people it is about.

A preference or a personal fact belongs to one person, and nobody else sees it. A method belongs to
everybody, so only an approver or an owner puts one in use.
"""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    Memory,
    MemoryKind,
    MemoryStatus,
    MemoryVersion,
    MemoryWrite,
    Person,
    Role,
    Trial,
)
from dobby.core.clock import Clock
from dobby.core.errors import Forbidden, Invalid, NotFound
from dobby.jobs.removal import EVIDENCE_GONE
from dobby.organisation.access import visible_to
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, MemoryRow, MemoryUseRow, MemoryVersionRow, TrialRow

from .guard import overreach

_LONGEST_SUBJECTS = 500  # characters of `applies_to`

_WHERE_INSTEAD = {
    "permissions": "Permissions are set under Setup, and approvals are given one by one.",
    "limits": "Limits are set under Setup or for each job.",
    "checks": "Checks are the same for every job and cannot be changed by advice.",
    "secrets": "Secrets do not belong in memory, because it is shown to models.",
}


class Memories:
    def __init__(
        self, database: Database, events: EventLog, clock: Clock, preferences: Preferences
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences

    async def visible(self, person: Person) -> list[Memory]:
        """Everybody's methods and this person's own memories, newest first."""
        kept = await self.still_kept()
        query = select(MemoryRow).where(_seen_by(person), kept).order_by(MemoryRow.id.desc())
        async with self._database.session() as session:
            rows = (await session.scalars(query)).all()
            return await self._views(session, list(rows), person)

    async def get(self, memory_id: str, person: Person) -> Memory:
        async with self._database.session() as session:
            row = await _require(session, memory_id, person)
            return (await self._views(session, [row], person))[0]

    async def add(self, write: MemoryWrite, person: Person) -> Memory:
        """What a person writes is in use at once, unless it is a method and somebody must agree."""
        now = self._clock.now()
        _refuse_unusable(write, now)
        status = write.status or MemoryStatus.ACTIVE
        if write.kind == MemoryKind.METHOD and not _may_decide(person):
            status = MemoryStatus.CANDIDATE
        row = MemoryRow(
            kind=write.kind,
            status=status,
            text=write.text.strip(),
            applies_to=write.applies_to.strip(),
            origin="person",
            person_id=None if write.kind == MemoryKind.METHOD else person.id,
            expires_at=write.expires_at,
            created_at=now,
            updated_at=now,
        )
        async with self._database.session() as session:
            await self._store(session, row, person.name)
            return (await self._views(session, [row], person))[0]

    async def change(self, memory_id: str, write: MemoryWrite, person: Person) -> Memory:
        """Correct a memory, put it in use, or retire it. The earlier wording is kept."""
        _refuse_unusable(write, self._clock.now())
        async with self._database.session() as session:
            row = await _require(session, memory_id, person, to_change=True)
            if write.kind != row.kind and MemoryKind.METHOD in (write.kind, row.kind):
                raise Invalid(
                    "A method is shared with everybody and a preference is not, so one cannot "
                    "become the other. Add a new memory instead."
                )
            row.kind = write.kind
            row.text = write.text.strip()
            row.applies_to = write.applies_to.strip()
            row.expires_at = write.expires_at
            row.status = write.status or row.status
            await self._changed(session, row, person.name)
            return (await self._views(session, [row], person))[0]

    async def remove(self, memory_id: str, person: Person) -> None:
        """Forget it, with its history and the record of which jobs used it."""
        async with self._database.session() as session:
            row = await _require(session, memory_id, person, to_change=True)
            await session.delete(row)
            await session.execute(delete(TrialRow).where(TrialRow.subject == memory_id))
            await self._events.append(
                session, None, "memory.changed", {"id": memory_id, "removed": True}, person.name
            )

    async def versions(self, memory_id: str, person: Person) -> list[MemoryVersion]:
        async with self._database.session() as session:
            await _require(session, memory_id, person)
            query = (
                select(MemoryVersionRow)
                .where(MemoryVersionRow.memory_id == memory_id)
                .order_by(MemoryVersionRow.version.desc())
            )
            return [MemoryVersion.model_validate(row) for row in await session.scalars(query)]

    async def revert(self, memory_id: str, version: int, person: Person) -> Memory:
        """Go back to an earlier wording. This is a change too, so it can be undone as well."""
        async with self._database.session() as session:
            row = await _require(session, memory_id, person, to_change=True)
            earlier = await session.get(MemoryVersionRow, (memory_id, version))
            if earlier is None:
                raise NotFound(f"This memory has no version {version}.")
            row.text, row.applies_to = earlier.text, earlier.applies_to
            row.status = earlier.status
            await self._changed(session, row, person.name)
            return (await self._views(session, [row], person))[0]

    async def propose(self, session: AsyncSession, row: MemoryRow) -> None:
        """Store a candidate that was learned from a job. Only a person can put it in use."""
        row.status = MemoryStatus.CANDIDATE
        await self._store(session, row, "learning")

    async def expire(self) -> int:
        """Forget what is past its date or older than the organisation keeps memories."""
        kept = await self.still_kept()
        async with self._database.session() as session:
            gone = (
                await session.scalars(delete(MemoryRow).where(~kept).returning(MemoryRow.id))
            ).all()
            if gone:
                await session.execute(delete(TrialRow).where(TrialRow.subject.in_(gone)))
                await self._events.append(session, None, "memory.changed", {"expired": len(gone)})
        return len(gone)

    async def still_kept(self) -> ColumnElement[bool]:
        """A condition on `MemoryRow`. An expired memory is out of use before it is deleted."""
        now = self._clock.now()
        kept = or_(MemoryRow.expires_at.is_(None), MemoryRow.expires_at > now)
        days = (await self._preferences.get()).organisation.memory_retention_days
        return kept if days is None else kept & (MemoryRow.updated_at > now - timedelta(days=days))

    async def _store(self, session: AsyncSession, row: MemoryRow, author: str) -> None:
        session.add(row)
        await self._keep_version(session, row, author, row.created_at)

    async def _changed(self, session: AsyncSession, row: MemoryRow, author: str) -> None:
        row.version += 1
        row.updated_at = self._clock.now()
        await self._keep_version(session, row, author, row.updated_at)

    async def _keep_version(
        self, session: AsyncSession, row: MemoryRow, author: str, at: datetime
    ) -> None:
        session.add(
            MemoryVersionRow(
                memory_id=row.id,
                version=row.version,
                status=row.status,
                text=row.text,
                applies_to=row.applies_to,
                author=author,
                created_at=at,
            )
        )
        data = {"id": row.id, "kind": row.kind, "status": row.status}
        await self._events.append(session, None, "memory.changed", data, author)

    async def _views(
        self, session: AsyncSession, rows: list[MemoryRow], person: Person
    ) -> list[Memory]:
        ids = [row.id for row in rows]
        uses = await session.execute(
            select(
                MemoryUseRow.memory_id,
                func.count(),
                func.count().filter(MemoryUseRow.helped.is_(True)),
            )
            .where(MemoryUseRow.memory_id.in_(ids))
            .group_by(MemoryUseRow.memory_id)
        )
        counts = {memory_id: (used, helped) for memory_id, used, helped in uses}
        trials: dict[str, TrialRow] = {}
        for trial in await session.scalars(
            select(TrialRow).where(TrialRow.subject.in_(ids)).order_by(TrialRow.at)
        ):
            trials[trial.subject] = trial
        jobs = select(JobRow.id).where(
            JobRow.id.in_([row.job_id for row in rows if row.job_id]), visible_to(person)
        )
        open_jobs = set(await session.scalars(jobs))
        views = []
        for row in rows:
            view = _view(row, counts.get(row.id, (0, 0)), trials.get(row.id))
            # The evidence quotes the job, and a method is seen by people who may not see that job.
            hidden = row.job_id not in open_jobs and row.evidence != EVIDENCE_GONE
            if row.person_id is None and hidden and person.role != Role.OWNER:
                view = view.model_copy(update={"evidence": "", "job_id": None})
            views.append(view)
        return views


def _view(row: MemoryRow, counts: tuple[int, int], trial: TrialRow | None) -> Memory:
    # A trial says nothing about words that were changed after it.
    current = trial if trial is not None and trial.candidate == row.text else None
    values: dict[str, Any] = {
        name: getattr(row, name)
        for name in Memory.model_fields
        if name not in ("uses", "helped", "trial")
    }
    return Memory(
        **values,
        uses=counts[0],
        helped=counts[1],
        trial=current and Trial.model_validate(current),
    )


def _seen_by(person: Person) -> ColumnElement[bool]:
    return or_(MemoryRow.person_id.is_(None), MemoryRow.person_id == person.id)


def _may_decide(person: Person) -> bool:
    return person.role in (Role.OWNER, Role.APPROVER)


async def _require(
    session: AsyncSession, memory_id: str, person: Person, *, to_change: bool = False
) -> MemoryRow:
    query = select(MemoryRow).where(MemoryRow.id == memory_id, _seen_by(person))
    row = await session.scalar(query.with_for_update() if to_change else query)
    if row is None:
        raise NotFound("There is no such memory.")
    if to_change and row.person_id is None and not _may_decide(person):
        raise Forbidden(
            "Methods are shared by everybody. Ask an approver or an owner to change it."
        )
    return row


def _refuse_unusable(write: MemoryWrite, now: datetime) -> None:
    if not write.text.strip():
        raise Invalid("Write down what is to be remembered.")
    if len(write.applies_to) > _LONGEST_SUBJECTS:
        raise Invalid("Say in fewer words when this applies: a few kinds of work or subjects.")
    if write.expires_at is not None and write.expires_at <= now:
        raise Invalid("The date until which this is kept has passed. Choose a later one.")
    if topic := overreach(f"{write.applies_to}. {write.text}"):
        raise Invalid(f"Dobby does not take advice about {topic}. {_WHERE_INSTEAD[topic]}")
