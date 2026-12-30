"""Starting one run of standing work.

Two promises are kept here: one occasion starts one job, and two runs of the same work never
overlap. The row of the standing work is locked while a run is created, so this holds for any
number of workers.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import FINAL_STATUSES, JobCreate, Limits, Person, Role, Trigger, TriggerKind
from dobby.core.canonical import to_json
from dobby.core.clock import Clock
from dobby.core.errors import Forbidden
from dobby.core.ids import new_id
from dobby.jobs.creation import JobCreation
from dobby.sources.files import Files
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, PersonRow, StandingWorkRow, TriggerDeliveryRow

from .ending import Endings
from .schedule import next_run

_PAYLOAD_NAME = "what-set-this-off.json"


@dataclass(frozen=True)
class Occasion:
    """What set a run off. The same key never starts a second one."""

    key: str
    payload: dict[str, Any] = field(default_factory=dict)  # written by strangers
    page_fingerprint: str = ""  # what the watched page looks like now


class Runs:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        creation: JobCreation,
        files: Files,
        endings: Endings,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._creation = creation
        self._files = files
        self._endings = endings

    async def start(
        self, row: StandingWorkRow, occasion: Occasion, *, by_hand: bool = False
    ) -> JobRow | None:
        """Start a job for this occasion, as the person who set the work up.

        Everything is checked again each time: that person may have lost their role, and the
        organisation may have narrowed its limits. Any such problem is raised as a `DobbyError`.
        Returns None when a run is still under way or the occasion was used already.
        """
        if await self.is_under_way(row.id):
            return None
        person, viewers = await self._people(row)
        file_ids = []
        if occasion.payload:
            content = to_json(occasion.payload).encode()
            file_ids = [(await self._files.intake(_PAYLOAD_NAME, content, person.id)).id]
        wanted = JobCreate(
            request=row.request,
            file_ids=file_ids,
            model=row.model,
            limits=Limits.model_validate(row.limits),
            viewers=viewers,
        )
        vetted = await self._creation.vet(wanted, person)
        async with self._database.session() as session:
            locked = await session.get(StandingWorkRow, row.id, with_for_update={"key_share": True})
            if locked is None or not (locked.active or by_hand):
                return None
            if await _is_under_way(session, row.id):
                return None
            now = self._clock.now()
            delivery = await _use(session, row.id, occasion, now)
            if delivery is None:
                return None
            job = await self._creation.insert(
                session, vetted, person, standing_id=row.id, untrusted=bool(occasion.payload)
            )
            job.title = row.title
            delivery.job_id, delivery.started_at = job.id, now
            if occasion.page_fingerprint:  # with the job, or this change would be found again
                locked.last_fingerprint = occasion.page_fingerprint
            await self._count(session, locked, now)
            return job

    async def is_under_way(self, standing_id: str) -> bool:
        async with self._database.session() as session:
            return await _is_under_way(session, standing_id)

    async def _count(self, session: AsyncSession, row: StandingWorkRow, now: datetime) -> None:
        trigger = Trigger.model_validate(row.trigger)
        was_due = row.next_run_at is not None and row.next_run_at <= now
        row.runs += 1
        row.last_run_at = now
        if trigger.kind == TriggerKind.CRON:
            row.next_run_at = next_run(trigger, now)
        if row.active and row.max_runs is not None and row.runs >= row.max_runs:
            times = "once" if row.max_runs == 1 else f"{row.max_runs} times"
            await self._endings.end(session, row, f"It has run {times}, as agreed.")
        elif row.active and was_due and trigger.kind == TriggerKind.ONCE:
            await self._endings.end(session, row, "It has run at the chosen time.")
        else:
            data = {"standing_id": row.id}
            await self._events.append(session, None, "standing.changed", data)

    async def _people(self, row: StandingWorkRow) -> tuple[Person, list[str]]:
        """Whose permission the run needs, and who may see it because they hear about it."""
        async with self._database.session() as session:
            owner = await session.get(PersonRow, row.created_by_id) if row.created_by_id else None
            if owner is None:
                raise Forbidden(
                    "The person who set this up is no longer here. Set it up again under your "
                    "own name."
                )
            if owner.role == Role.VIEWER:
                raise Forbidden(f"{owner.name} may no longer start jobs.")
            here = await session.scalars(
                select(PersonRow.id).where(PersonRow.id.in_(row.recipients))
            )
            return Person.model_validate(owner), sorted(here)


async def _is_under_way(session: AsyncSession, standing_id: str) -> bool:
    unfinished = exists().where(
        JobRow.standing_id == standing_id, JobRow.status.not_in(FINAL_STATUSES)
    )
    return bool(await session.scalar(select(unfinished)))


async def _use(
    session: AsyncSession, standing_id: str, occasion: Occasion, now: datetime
) -> TriggerDeliveryRow | None:
    """The record of this occasion, unless it has already started a run."""
    row = TriggerDeliveryRow
    await session.execute(
        insert(row)
        .values(
            id=new_id("trg"),
            standing_id=standing_id,
            delivery_key=occasion.key,
            payload=occasion.payload,
            at=now,
            told=False,
        )
        .on_conflict_do_nothing()
    )
    return await session.scalar(
        select(row).where(
            row.standing_id == standing_id,
            row.delivery_key == occasion.key,
            row.started_at.is_(None),
        )
    )
