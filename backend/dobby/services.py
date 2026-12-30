"""Everything the API and the worker share, built once in each process.

To add a service: add a field, and build it in `build_services` from the ones above it.
"""

from dataclasses import dataclass

from dobby.core.clock import Clock, SystemClock
from dobby.core.config import Settings
from dobby.core.crypto import KeyRing, SecretBox
from dobby.core.logs import Redactor
from dobby.organisation.people import People
from dobby.organisation.preferences import Preferences
from dobby.organisation.sessions import Sessions
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.files import FileStore
from dobby.store.garbage import GarbageCollector
from dobby.store.session import Database


@dataclass(frozen=True)
class Services:
    settings: Settings
    redactor: Redactor
    clock: Clock
    secrets: SecretBox
    database: Database
    events: EventLog
    blobs: Blobs
    garbage: GarbageCollector
    files: FileStore
    people: People
    sessions: Sessions
    preferences: Preferences

    async def prepare(self) -> None:
        """What a fresh installation needs before it can answer. Harmless to repeat."""
        self.secrets.prepare()
        await self.people.ensure_owner()

    async def close(self) -> None:
        await self.events.close()
        await self.database.close()


def build_services(settings: Settings, clock: Clock | None = None) -> Services:
    """Connects nothing and writes nothing: that happens on first use."""
    clock = clock or SystemClock()
    redactor = Redactor()
    for secret in settings.secrets():
        redactor.learn(secret)
    secrets = SecretBox(KeyRing(settings.key_file), on_open=redactor.learn)
    database = Database(settings.database_url.get_secret_value())
    events = EventLog(database, clock)
    blobs = Blobs(settings.blob_dir)
    return Services(
        settings=settings,
        redactor=redactor,
        clock=clock,
        secrets=secrets,
        database=database,
        events=events,
        blobs=blobs,
        garbage=GarbageCollector(database, blobs, clock),
        files=FileStore(database, blobs, clock),
        people=People(database, events, clock),
        sessions=Sessions(database, clock),
        preferences=Preferences(database, events, clock),
    )
