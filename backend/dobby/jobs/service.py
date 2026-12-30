"""Creating, reading and deleting jobs, for everyone who deals with whole jobs."""

from collections.abc import Collection, Sequence

from dobby.contract import JobCard, JobCreate, JobDetail, JobStatus, Person
from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import JobRow

from .cards import cards
from .creation import JobCreation
from .detail import JobReader
from .removal import Removal
from .search import find_jobs
from .sharing import Sharing


class Jobs:
    def __init__(
        self,
        database: Database,
        preferences: Preferences,
        creation: JobCreation,
        reader: JobReader,
        removal: Removal,
        sharing: Sharing,
    ) -> None:
        self._database = database
        self._preferences = preferences
        self._creation = creation
        self._reader = reader
        self._removal = removal
        self._sharing = sharing

    async def create(
        self,
        wanted: JobCreate,
        person: Person,
        *,
        standing_id: str | None = None,
        key: str | None = None,
    ) -> JobRow:
        """Check the request and put the job in the queue. The same `key` never makes two jobs."""
        return await self._creation.create(wanted, person, standing_id=standing_id, key=key)

    async def detail(self, job_id: str, reader: Person | None = None) -> JobDetail:
        """Everything about a job. The caller has checked that the reader may see it."""
        return await self._reader.detail(job_id, reader)

    async def card(self, job_id: str) -> JobCard:
        return await self._reader.card(job_id)

    async def find(
        self,
        person: Person,
        *,
        statuses: Sequence[JobStatus] = (),
        text: str = "",
        standing_id: str | None = None,
        before: str | None = None,
        limit: int = 50,
    ) -> list[JobCard]:
        """Jobs the person may see, newest first. `before` is the last one of the previous page."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            rows = await find_jobs(
                session,
                person,
                statuses=statuses,
                text=text,
                standing_id=standing_id,
                before=before,
                limit=limit,
            )
            return await cards(session, rows, settings)

    async def share(
        self, job_id: str, viewers: Collection[str], approvers: Collection[str], person: Person
    ) -> None:
        """Say again who else may see the job and who may approve its actions, by their ids."""
        await self._sharing.set(job_id, viewers, approvers, person)

    async def delete(self, job_id: str, person: Person) -> None:
        """Delete a job with everything it holds. One that a worker is acting on is stopped
        first and goes within a minute or so of ending."""
        await self._removal.delete(job_id, person)

    async def expire(self) -> int:
        """Housekeeping: delete the jobs that were stopped in order to be deleted, and finished
        jobs older than the organisation keeps them."""
        return await self._removal.finish_deletions() + await self._removal.expire()
