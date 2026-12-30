"""Who besides the requester may see a job, and who may also approve its actions."""

from collections.abc import Collection

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Person, Role
from dobby.core.errors import Invalid
from dobby.organisation.access import Authority, require_job
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobGrantRow, PersonRow

_MAY_APPROVE = frozenset({Role.OWNER, Role.APPROVER})


class Sharing:
    def __init__(self, database: Database, events: EventLog) -> None:
        self._database = database
        self._events = events

    async def set(
        self, job_id: str, viewers: Collection[str], approvers: Collection[str], person: Person
    ) -> None:
        """Replace the people named for a job. `viewers` and `approvers` are ids of people.

        Somebody who is no longer named loses sight of the job at once. What they approved and
        has not happened yet is not carried out: an approval is checked again when it is used.
        """
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            grants = await grants_for(session, viewers, approvers, job.requested_by_id)
            await session.execute(delete(JobGrantRow).where(JobGrantRow.job_id == job_id))
            session.add_all(
                JobGrantRow(job_id=job_id, person_id=person_id, can_approve=can_approve)
                for person_id, can_approve in grants.items()
            )
            await self._events.append(
                session, job_id, "limits.changed", {"part": "people"}, person.name
            )


async def grants_for(
    session: AsyncSession,
    viewers: Collection[str],
    approvers: Collection[str],
    requester_id: str | None,
) -> dict[str, bool]:
    """By person id, whether they may also approve. The requester needs no grant."""
    ids = {*viewers, *approvers}
    if not ids:
        return {}
    rows = await session.scalars(select(PersonRow).where(PersonRow.id.in_(ids)))
    people = {row.id: row for row in rows}
    if missing := ids - people.keys():
        raise Invalid(
            "Someone named for this job is no longer here. Choose people from the list.",
            person_ids=sorted(missing),
        )
    unable = [people[i].name for i in approvers if people[i].role not in _MAY_APPROVE]
    if unable:
        raise Invalid(
            f"{', '.join(unable)} cannot approve actions. An owner can give them the approver role."
        )
    return {each: each in approvers for each in ids if each != requester_id}
