"""Setting up, changing and stopping standing work."""

import secrets

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Limits, Person, StandingWork, StandingWrite, Trigger, TriggerKind
from dobby.core.canonical import sha256
from dobby.core.clock import Clock
from dobby.core.crypto import SecretBox
from dobby.core.errors import Invalid
from dobby.jobs.limits import as_stated, require_allowed
from dobby.jobs.models import ModelChoices
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import PersonRow, StandingWorkRow, TriggerDeliveryRow

from .answers import forget
from .records import StandingReader, hook_context, require_standing
from .runs import ORDERED_BY_HAND, Runs
from .schedule import next_run, require_possible


class StandingWorks:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        secrets: SecretBox,
        preferences: Preferences,
        models: ModelChoices,
        reader: StandingReader,
        runs: Runs,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._secrets = secrets
        self._preferences = preferences
        self._models = models
        self._reader = reader
        self._runs = runs

    async def visible(self, person: Person) -> list[StandingWork]:
        async with self._database.session() as session:
            return await self._reader.visible(session, person)

    async def add(self, write: StandingWrite, person: Person) -> StandingWork:
        await self._vet(write)
        require_possible(write.trigger, self._clock.now())
        async with self._database.session() as session:
            await _require_people(session, set(write.recipients))
            row = StandingWorkRow(
                title=write.title.strip(),
                request=write.request,
                trigger=_stored(write.trigger),
                limits=as_stated(write.limits),
                created_by_id=person.id,
                created_at=self._clock.now(),
            )
            row.active = write.active
            session.add(row)
            self._apply(row, write)
            self._set_out(row, write)
            return await self._changed(session, row, person)

    async def change(self, standing_id: str, write: StandingWrite, person: Person) -> StandingWork:
        """Replace the whole description. Runs and history stay; an ended one can start again."""
        await self._vet(write)
        async with self._database.session() as session:
            row = await require_standing(session, person, standing_id, change=True)
            await _require_people(session, set(write.recipients) - set(row.recipients))
            other_trigger = _stored(write.trigger) != row.trigger
            resumed = write.active and not row.active
            if other_trigger or (resumed and write.trigger.kind == TriggerKind.ONCE):
                require_possible(write.trigger, self._clock.now())
            self._apply(row, write)
            if write.active and row.created_by_id is None:
                row.created_by_id = person.id  # who set it up has gone, and it needs somebody
            if other_trigger:
                await _forget_deliveries(session, row.id)
            elif row.active and not write.active:  # nor what somebody had asked for before
                await _forget_deliveries(session, row.id, ORDERED_BY_HAND)
            if other_trigger or write.active != row.active:
                self._set_out(row, write)
            if row.active and row.max_runs is not None and row.runs >= row.max_runs:
                raise Invalid(
                    f"It has used {row.runs} of {row.max_runs} agreed runs. Allow more of them."
                )
            return await self._changed(session, row, person)

    async def remove(self, standing_id: str, person: Person) -> None:
        """Jobs it has started stay, and one that is under way continues."""
        async with self._database.session() as session:
            row = await require_standing(session, person, standing_id, change=True)
            await session.delete(row)
            data = {"standing_id": standing_id}
            await self._events.append(session, None, "standing.changed", data, person.name)

    async def forget_answer(self, standing_id: str, question: str, person: Person) -> StandingWork:
        """Later runs are asked again. One that is under way keeps what it was told."""
        async with self._database.session() as session:
            row = await require_standing(session, person, standing_id, change=True)
            forget(row, question)
            return await self._changed(session, row, person)

    async def run_now(self, standing_id: str, person: Person) -> StandingWork:
        """One run outside the schedule, which stays as it is. Also works when it is paused. A run
        that waits for somebody is told to finish, and the new one starts when it has."""
        async with self._database.session() as session:
            row = await require_standing(session, person, standing_id, change=True)
        await self._runs.start_by_hand(row, person)
        async with self._database.session() as session:
            row = await require_standing(session, person, standing_id)
            return (await self._reader.views(session, [row], person))[0]

    async def _vet(self, write: StandingWrite) -> None:
        now = self._clock.now()
        limits = write.limits or Limits()
        if limits.deadline_at is not None and write.trigger.kind != TriggerKind.ONCE:
            raise Invalid(
                "A fixed deadline would only suit the first run. Limit the working time instead."
            )
        if not write.request.strip() or not write.title.strip():
            raise Invalid("Give it a title and say what should be done.")
        if not write.active:
            return  # pausing is always possible, also when the rest is no longer permitted
        if write.ends_at is not None and write.ends_at <= now:
            raise Invalid("The end date has already passed. Choose a later one.")
        settings = await self._preferences.get()
        require_allowed(limits, settings.organisation, now)
        if write.model or settings.default_model:
            await self._models.default_or(write.model, settings, limits)

    def _apply(self, row: StandingWorkRow, write: StandingWrite) -> None:
        row.title, row.request = write.title.strip(), write.request
        row.limits = as_stated(write.limits)
        row.model = write.model
        row.notify = write.notify
        row.recipients = list(dict.fromkeys(write.recipients))
        row.run_if_missed = write.run_if_missed
        row.ends_at = write.ends_at
        row.max_runs = write.max_runs
        row.paused_at = None  # a person has looked, also if they leave it off

    def _set_out(self, row: StandingWorkRow, write: StandingWrite) -> None:
        """Begin again with this trigger, from now."""
        trigger = _stored(write.trigger)
        if trigger != row.trigger:
            row.trigger = trigger
            row.last_fingerprint = ""
        if row.active and not write.active:
            row.end_reason = "Paused by a person."
        elif write.active:
            row.end_reason = ""
        row.active = write.active
        row.failures = 0
        row.next_run_at = None
        if write.active:
            now = self._clock.now()
            # A page is looked at right away, so that the next change can be told from it.
            watching = write.trigger.kind == TriggerKind.PAGE_CHANGE
            row.next_run_at = now if watching else next_run(write.trigger, now)
        self._set_hook(row, write.trigger)

    def _set_hook(self, row: StandingWorkRow, trigger: Trigger) -> None:
        """A webhook keeps its address for as long as it is one."""
        if trigger.kind != TriggerKind.WEBHOOK:
            row.hook_token_hash = row.sealed_hook_token = None
        elif row.hook_token_hash is None:
            token = secrets.token_urlsafe(32)
            row.hook_token_hash = sha256(token.encode())
            row.sealed_hook_token = self._secrets.seal(token, context=hook_context(row.id))

    async def _changed(
        self, session: AsyncSession, row: StandingWorkRow, person: Person
    ) -> StandingWork:
        await session.flush()
        data = {"standing_id": row.id}
        await self._events.append(session, None, "standing.changed", data, person.name)
        return (await self._reader.views(session, [row], person))[0]


def _stored(trigger: Trigger) -> dict[str, object]:
    return trigger.model_dump(mode="json", exclude={"hook_path"})


async def _forget_deliveries(
    session: AsyncSession, standing_id: str, *which: ColumnElement[bool]
) -> None:
    """Those that wait for their run, because they were meant for work that is no more."""
    delivery = TriggerDeliveryRow
    waits = delivery.started_at.is_(None)
    await session.execute(
        delete(delivery).where(delivery.standing_id == standing_id, waits, *which)
    )


async def _require_people(session: AsyncSession, ids: set[str]) -> None:
    here = await session.scalars(select(PersonRow.id).where(PersonRow.id.in_(ids)))
    if missing := ids - set(here):
        raise Invalid(
            "Someone who should hear about it is no longer here. Choose people from the list.",
            person_ids=sorted(missing),
        )
