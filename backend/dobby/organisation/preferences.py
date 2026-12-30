"""Settings that people change while Dobby runs."""

from decimal import Decimal
from zoneinfo import available_timezones

from sqlalchemy.dialects.postgresql import insert

from dobby.contract import Limits, OrganisationPolicy, Permission, Settings, Verb
from dobby.core.clock import Clock
from dobby.core.errors import Invalid
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import SettingsRow


def first_settings() -> Settings:
    """What a new installation starts with: careful enough to leave alone, and all visible."""
    return Settings(
        organisation=OrganisationPolicy(
            max_job_usd=Decimal(25),
            max_day_usd=Decimal(50),
            permissions={
                Verb.INSPECT: Permission.ALLOW,
                Verb.DRAFT: Permission.ALLOW,
                Verb.CHANGE: Permission.ASK,
                Verb.SHARE: Permission.ASK,
                Verb.PUBLISH: Permission.ASK,
                Verb.SPEND: Permission.ASK,
            },
        ),
        defaults=Limits(budget_usd=Decimal(5), working_minutes=120),
    )


class Preferences:
    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock

    async def get(self) -> Settings:
        async with self._database.session() as session:
            row = await session.get(SettingsRow, 1)
            return first_settings() if row is None else Settings.model_validate(row.data)

    async def put(self, settings: Settings, by: str) -> Settings:
        if settings.timezone not in available_timezones():
            raise Invalid(
                f'"{settings.timezone}" is not a time zone. Use a name such as Europe/London.'
            )
        values = {
            "data": settings.model_dump(mode="json"),
            "updated_at": self._clock.now(),
            "updated_by": by,
        }
        async with self._database.session() as session:
            await session.execute(
                insert(SettingsRow)
                .values(id=1, **values)
                .on_conflict_do_update(index_elements=[SettingsRow.id], set_=values)
            )
            await self._events.append(session, None, "settings.changed", {"part": "settings"}, by)
        return settings
