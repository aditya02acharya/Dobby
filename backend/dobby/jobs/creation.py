"""Turning a request into a job, once everything it asks for is known to be possible."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import JobCreate, MaterialIn, Person, Role
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Forbidden, Invalid
from dobby.organisation.preferences import Preferences
from dobby.sources.materials import Materials, require_own
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobGrantRow, JobRow, RoundRow

from .limits import as_stated, require_allowed
from .models import ModelChoices
from .sharing import grants_for

_LONGEST_TITLE = 80


@dataclass(frozen=True)
class Vetted:
    """A request that may become a job: models exist, limits fit and people are known."""

    wanted: JobCreate
    model: str
    review_model: str | None
    grants: dict[str, bool]  # person id: whether they may also approve


class JobCreation:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        models: ModelChoices,
        materials: Materials,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._models = models
        self._materials = materials

    async def create(
        self,
        wanted: JobCreate,
        person: Person,
        *,
        standing_id: str | None = None,
        key: str | None = None,
    ) -> JobRow:
        key = key or None
        if key and (existing := await self._existing(person, key)):
            return _same_request(existing, wanted)
        vetted = await self.vet(wanted, person)
        try:
            async with self._database.session() as session:
                return await self.insert(session, vetted, person, standing_id=standing_id, key=key)
        except IntegrityError:
            # Another request with this key was quicker, or a person was removed after the check.
            # Checking again says which.
            if key and (existing := await self._existing(person, key)):
                return _same_request(existing, wanted)
            await self.vet(wanted, person)
            raise

    async def vet(self, wanted: JobCreate, person: Person) -> Vetted:
        """Refuse now, in words the person can act on, whatever would only fail later."""
        if person.role == Role.VIEWER:
            raise Forbidden("Your role lets you read jobs but not start them. Ask an owner.")
        if not wanted.request.strip():
            raise Invalid("Say what you want done.")
        settings = await self._preferences.get()
        if wanted.limits:
            require_allowed(wanted.limits, settings.organisation, self._clock.now())
        model = await self._models.default_or(wanted.model, settings, wanted.limits)
        review_model = wanted.review_model
        if review_model:
            await self._models.require_usable(review_model, settings, wanted.limits)
        async with self._database.session() as session:
            await require_own(session, person, [each.file_id for each in _material(wanted)])
            grants = await grants_for(session, wanted.viewers, wanted.approvers, person.id)
        return Vetted(wanted, model, review_model, grants)

    async def insert(
        self,
        session: AsyncSession,
        vetted: Vetted,
        person: Person,
        *,
        standing_id: str | None = None,
        key: str | None = None,
        untrusted: bool = False,
    ) -> JobRow:
        """Add the job in the caller's transaction. `untrusted`: a stranger wrote part of it."""
        now = self._clock.now()
        wanted = vetted.wanted
        job = JobRow(
            title=title_from(wanted.request),
            request=wanted.request,
            model=vetted.model,
            review_model=vetted.review_model,
            limits=as_stated(wanted.limits),
            requested_by=person.name,
            requested_by_id=person.id,
            standing_id=standing_id,
            idempotency_key=key,
            clock_since=now,
            read_untrusted=untrusted,
            created_at=now,
            updated_at=now,
        )
        session.add(job)
        session.add_all(
            JobGrantRow(job_id=job.id, person_id=person_id, can_approve=can_approve)
            for person_id, can_approve in vetted.grants.items()
        )
        session.add(
            RoundRow(
                job_id=job.id,
                number=1,
                by=person.name,
                opened_at=now,
                model=job.model,
                review_model=job.review_model,
            )
        )
        data = {"standing_id": standing_id} if standing_id else {}
        await self._events.append(session, job.id, "job.created", data, person.name)
        await self._materials.add(session, job, _material(wanted), person)
        return job

    async def _existing(self, person: Person, key: str) -> JobRow | None:
        query = select(JobRow).where(
            JobRow.requested_by_id == person.id, JobRow.idempotency_key == key
        )
        async with self._database.session() as session:
            return await session.scalar(query)


def title_from(request: str) -> str:
    """The first line of the request, until the agent has understood it and names the job."""
    line = next((line.strip() for line in request.splitlines() if line.strip()), "Untitled")
    if len(line) <= _LONGEST_TITLE:
        return line
    return line[: _LONGEST_TITLE - 1].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def _material(wanted: JobCreate) -> list[MaterialIn]:
    return wanted.materials or [MaterialIn(file_id=file_id) for file_id in wanted.file_ids]


def _same_request(job: JobRow, wanted: JobCreate) -> JobRow:
    if job.request != wanted.request:
        raise Conflict(
            "This Idempotency-Key was already used for another request. Use a new key.",
            job_id=job.id,
        )
    return job
