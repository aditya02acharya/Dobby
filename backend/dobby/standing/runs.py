"""Starting one run of standing work.

Two promises are kept here: one occasion starts one job, and two runs of the same work never
overlap. The row of the standing work is locked while a run is created, so this holds for any
number of workers.

A run that waits for a person does not hold up the next one for ever. When that is due, and the
person has had an hour to answer, the old one ends with what it has and says what it still needed to
know. Without the hour, webhooks that call every minute would end every run a minute after it asked.
What comes meanwhile is only late: a delivery waits for its turn, a page is looked at afterwards,
and a schedule stays due, unless its person wants no late runs. After three runs that nobody
answered the work pauses, so a night without an answer costs three runs and not one for each call.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Select, exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    CommandCreate,
    CommandKind,
    CommandStatus,
    FileOrigin,
    JobCreate,
    JobStatus,
    Limits,
    Person,
    Role,
    Trigger,
    TriggerKind,
)
from dobby.core.canonical import to_json
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Forbidden
from dobby.core.ids import new_id
from dobby.jobs.commands import Commands
from dobby.jobs.creation import JobCreation
from dobby.sources.files import Files
from dobby.store.events import EventLog
from dobby.store.job_state import NEXT_RUN
from dobby.store.session import Database
from dobby.store.tables import (
    CommandRow,
    JobRow,
    PersonRow,
    StandingWorkRow,
    TriggerDeliveryRow,
)

from .answers import give
from .ending import Endings
from .reports import pause_if_it_keeps_failing
from .schedule import next_run

_PAYLOAD_NAME = "what-set-this-off.json"
_FOR_A_PERSON = ("question", "approval", "limit")  # and not for a model or for tomorrow
_TIME_TO_ANSWER = timedelta(hours=1)
_BY_HAND = "now:"  # begins the key of an occasion that is a person's word

_UNUSED = TriggerDeliveryRow.started_at.is_(None)
ORDERED_BY_HAND = TriggerDeliveryRow.delivery_key.startswith(_BY_HAND)


@dataclass(frozen=True)
class Occasion:
    """What set a run off. The same key never starts a second one."""

    key: str
    payload: dict[str, Any] = field(default_factory=dict)  # written by strangers
    page_fingerprint: str = ""  # what the watched page looks like now

    @property
    def by_hand(self) -> bool:
        return self.key.startswith(_BY_HAND)


class Runs:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        creation: JobCreation,
        commands: Commands,
        files: Files,
        endings: Endings,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._creation = creation
        self._commands = commands
        self._files = files
        self._endings = endings

    async def start(self, row: StandingWorkRow, occasion: Occasion) -> JobRow | None:
        """Start a job for this occasion, as the person who set the work up.

        Everything is checked again each time: that person may have lost their role, and the
        organisation may have narrowed its limits. Any such problem is raised as a `DobbyError`.
        Returns None when a run is still under way or the occasion was used already. If that run
        waits for a person who has had time to answer, it is told to finish, and the occasion stays
        due until it has.
        """
        if await self.is_under_way(row.id):
            if not occasion.by_hand:
                await self._finish_what_waits(
                    row.id, looked_at_a_page=bool(occasion.page_fingerprint)
                )
            return None
        person, viewers = await self._people(row)
        file_ids = []
        if occasion.payload:
            content = to_json(occasion.payload).encode()
            sent = row.trigger["kind"] == TriggerKind.WEBHOOK
            origin = FileOrigin(how="webhook") if sent else FileOrigin()
            file = await self._files.intake(_PAYLOAD_NAME, content, person.id, origin=origin)
            file_ids = [file.id]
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
            if locked is None or not (locked.active or occasion.by_hand):
                return None
            if await _is_under_way(session, row.id):
                return None
            now = self._clock.now()
            if not occasion.by_hand and await self._failed_again(session, locked, now):
                return None
            delivery = await _use(session, row.id, occasion, now)
            if delivery is None:
                return None
            job = await self._creation.insert(
                session, vetted, person, standing_id=row.id, untrusted=bool(occasion.payload)
            )
            job.title = row.title
            give(session, locked, job)
            delivery.job_id, delivery.started_at = job.id, now
            if occasion.page_fingerprint:  # with the job, or this change would be found again
                locked.last_fingerprint = occasion.page_fingerprint
            await self._count(session, locked, now)
            return job

    async def start_by_hand(self, row: StandingWorkRow, person: Person) -> None:
        """Now, or as soon as the run that waits has ended: whoever may answer it has said that
        they want a new one instead."""
        async with self._database.session() as session:
            ordered = await session.scalar(
                select(TriggerDeliveryRow.delivery_key)
                .where(TriggerDeliveryRow.standing_id == row.id, ORDERED_BY_HAND, _UNUSED)
                .limit(1)
            )
        occasion = Occasion(ordered or f"{_BY_HAND}{new_id('run')}")
        if await self.start(row, occasion) is not None or ordered:
            return  # pressed twice, it is still one run
        async with self._database.session() as session:
            waits = select(JobRow).where(
                JobRow.standing_id == row.id, JobRow.status == JobStatus.WAITING
            )
            job = await session.scalar(waits.limit(1).with_for_update())
            if job is None:
                raise Conflict(
                    "A run is still under way. The next one can start when it has ended."
                )
            finish = CommandCreate(kind=CommandKind.FINISH)
            await self._commands.send_within(session, job, finish, person)
            await _use(session, row.id, occasion, self._clock.now())

    async def _failed_again(
        self, session: AsyncSession, row: StandingWorkRow, now: datetime
    ) -> bool:
        """A run may have ended since the scheduler last looked at those that did. If it was one
        failure too many, the work is paused here, before yet another run starts."""
        delivery = TriggerDeliveryRow
        last = await session.scalar(
            select(JobRow)
            .join(delivery, delivery.job_id == JobRow.id)
            .where(delivery.standing_id == row.id, delivery.reported_at.is_(None))
            .where(JobRow.status.in_(FINAL_STATUSES))
            .order_by(JobRow.id.desc())
            .limit(1)
        )
        return last is not None and await pause_if_it_keeps_failing(
            session, self._endings, row, last, now
        )

    async def is_under_way(self, standing_id: str) -> bool:
        async with self._database.session() as session:
            return await _is_under_way(session, standing_id)

    async def is_busy(self, standing_id: str) -> bool:
        """Under way, and nothing that the next occasion could end."""
        async with self._database.session() as session:
            waits = await session.scalar(self._waited_long_enough(standing_id))
            return waits is None and await _is_under_way(session, standing_id)

    async def _finish_what_waits(self, standing_id: str, *, looked_at_a_page: bool) -> None:
        async with self._database.session() as session:
            waits = self._waited_long_enough(standing_id)
            job = await session.scalar(waits.with_for_update())
            # Asked again now that the job is locked: somebody else may just have told it.
            if job is None or await session.scalar(waits) is None:
                return
            await self._commands.finish_for_the_next_run(session, job)
            if looked_at_a_page:  # the look counted as done, and nothing came of it
                row = await session.get(StandingWorkRow, standing_id, with_for_update=True)
                if row is not None and row.active:
                    row.next_run_at = self._clock.now()

    def _waited_long_enough(self, standing_id: str) -> Select[JobRow]:
        """The run that waits for a person, once they have had time to answer. Each answer and each
        new question starts the time anew."""
        since = self._clock.now() - _TIME_TO_ANSWER
        return _waiting_for_a_person(standing_id).where(JobRow.clock_since <= since)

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


def _waiting_for_a_person(standing_id: str) -> Select[JobRow]:
    """The run that does, unless it was told before what it is told now."""
    told = exists().where(
        CommandRow.job_id == JobRow.id,
        CommandRow.round == JobRow.round,
        or_(CommandRow.by == NEXT_RUN, CommandRow.status == CommandStatus.RECEIVED),
        CommandRow.kind.in_((CommandKind.FINISH, CommandKind.CANCEL)),
    )
    return (
        select(JobRow)
        .where(
            JobRow.standing_id == standing_id,
            JobRow.status == JobStatus.WAITING,
            JobRow.waiting_for.in_(_FOR_A_PERSON),
            ~told,
        )
        .limit(1)
    )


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
            _UNUSED,
        )
    )
