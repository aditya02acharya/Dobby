"""Turning a request into a job, once everything it asks for is known to be possible."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import JobCreate, Person, Role
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Forbidden, Invalid
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import FileRow, JobFileRow, JobGrantRow, JobRow, PersonRow

from .limits import as_stated, require_allowed
from .models import ModelChoices

_LONGEST_TITLE = 80
_MAY_APPROVE = frozenset({Role.OWNER, Role.APPROVER})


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
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._models = models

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
            # Another request with this key was quicker, or a file or person was removed after the
            # check. Checking again says which.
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
            await _require_own_files(session, person, wanted.file_ids)
            grants = await _grants(session, wanted, person)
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
            JobFileRow(job_id=job.id, file_id=file_id) for file_id in dict.fromkeys(wanted.file_ids)
        )
        session.add_all(
            JobGrantRow(job_id=job.id, person_id=person_id, can_approve=can_approve)
            for person_id, can_approve in vetted.grants.items()
        )
        data = {"standing_id": standing_id} if standing_id else {}
        await self._events.append(session, job.id, "job.created", data, person.name)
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


def _same_request(job: JobRow, wanted: JobCreate) -> JobRow:
    if job.request != wanted.request:
        raise Conflict(
            "This Idempotency-Key was already used for another request. Use a new key.",
            job_id=job.id,
        )
    return job


async def _require_own_files(session: AsyncSession, person: Person, ids: Sequence[str]) -> None:
    """Only what the person uploaded. Reading someone's job does not include reusing its files."""
    if not ids:
        return
    query = select(FileRow.id).where(FileRow.id.in_(ids))
    if person.role != Role.OWNER:
        query = query.where(FileRow.uploaded_by_id == person.id)
    missing = set(ids) - set(await session.scalars(query))
    if missing:
        raise Invalid(
            "An attached file is no longer there, or someone else uploaded it. Attach it again.",
            file_ids=sorted(missing),
        )


async def _grants(session: AsyncSession, wanted: JobCreate, person: Person) -> dict[str, bool]:
    ids = {*wanted.viewers, *wanted.approvers}
    if not ids:
        return {}
    rows = await session.scalars(select(PersonRow).where(PersonRow.id.in_(ids)))
    people = {row.id: row for row in rows}
    if missing := ids - people.keys():
        raise Invalid(
            "Someone named for this job is no longer here. Choose people from the list.",
            person_ids=sorted(missing),
        )
    unable = [people[i].name for i in wanted.approvers if people[i].role not in _MAY_APPROVE]
    if unable:
        raise Invalid(
            f"{', '.join(unable)} cannot approve actions. An owner can give them the approver role."
        )
    approvers = set(wanted.approvers)
    return {person_id: person_id in approvers for person_id in ids if person_id != person.id}
