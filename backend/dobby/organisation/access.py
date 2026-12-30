"""Who may see, steer and approve a job, and who may open a file."""

from enum import StrEnum

from sqlalchemy import ColumnElement, exists, false, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Person, Role
from dobby.core.errors import Forbidden, NotFound
from dobby.store.tables import FileRow, JobFileRow, JobGrantRow, JobRow, PersonRow


class Authority(StrEnum):
    VIEW = "view"  # the owner, the requester, and anyone the job names
    CHANGE = "change"  # the owner and the requester
    APPROVE = "approve"  # the owner, and an approver who requested the job or is named for it


def visible_to(person: Person) -> ColumnElement[bool]:
    """A condition on `JobRow` for queries that list jobs."""
    if person.role == Role.OWNER:
        return true()
    named = exists().where(JobGrantRow.job_id == JobRow.id, JobGrantRow.person_id == person.id)
    return or_(JobRow.requested_by_id == person.id, named)


def changeable_by(person: Person) -> ColumnElement[bool]:
    """A condition on `JobRow`: what `require_job` with `Authority.CHANGE` lets through."""
    if person.role == Role.OWNER:
        return true()
    if person.role == Role.VIEWER:
        return false()
    return JobRow.requested_by_id == person.id


def approvable_by(person: Person) -> ColumnElement[bool]:
    """A condition on `JobRow`: what `require_job` with `Authority.APPROVE` lets through."""
    if person.role == Role.OWNER:
        return true()
    if person.role != Role.APPROVER:
        return false()
    named = exists().where(
        JobGrantRow.job_id == JobRow.id,
        JobGrantRow.person_id == person.id,
        JobGrantRow.can_approve,
    )
    return or_(JobRow.requested_by_id == person.id, named)


def may_change(person: Person, job: JobRow) -> bool:
    if person.role == Role.OWNER:
        return True
    return job.requested_by_id == person.id and person.role != Role.VIEWER


async def require_job(
    session: AsyncSession,
    person: Person,
    job_id: str,
    authority: Authority = Authority.VIEW,
    *,
    lock: bool = False,
) -> JobRow:
    """The job, or an error that does not reveal jobs the person may not see.

    With `lock`, nobody else can change its row until the transaction ends.
    """
    query = select(JobRow).where(JobRow.id == job_id, visible_to(person))
    if lock:
        # `key_share` lets others add rows that refer to the job meanwhile.
        query = query.with_for_update(of=JobRow, key_share=True)
        query = query.execution_options(populate_existing=True)
    job = await session.scalar(query)
    if job is None:
        raise NotFound("There is no such job, or you may not see it.")
    if authority == Authority.VIEW or person.role == Role.OWNER:
        return job
    if authority == Authority.CHANGE:
        if may_change(person, job):
            return job
        raise Forbidden(f"Only {job.requested_by} or an owner may change this job.")
    requested = job.requested_by_id == person.id
    if person.role == Role.APPROVER and (requested or await _may_approve(session, person, job_id)):
        return job
    raise Forbidden("Only an owner or an approver named for this job may decide this.")


async def names_of_changers(session: AsyncSession, job: JobRow) -> list[str]:
    """Who gets through `Authority.CHANGE`: the requester first, then the owners."""
    query = (
        select(PersonRow.name)
        .where(
            or_(
                PersonRow.role == Role.OWNER,
                (PersonRow.id == job.requested_by_id) & (PersonRow.role != Role.VIEWER),
            )
        )
        .order_by((PersonRow.id == job.requested_by_id).desc().nulls_last(), PersonRow.name)
    )
    return list(await session.scalars(query))


async def require_file(session: AsyncSession, person: Person, file_id: str) -> FileRow:
    """A file the person uploaded, or that belongs to a job they may see. One that was taken out of
    a job, perhaps because it should never have been there, no longer belongs to it."""
    file = await session.get(FileRow, file_id)
    if file is not None and (
        person.role == Role.OWNER
        or file.uploaded_by_id == person.id
        or await _in_visible_job(session, person, file_id)
    ):
        return file
    raise NotFound("There is no such file, or you may not open it.")


async def _in_visible_job(session: AsyncSession, person: Person, file_id: str) -> bool:
    query = (
        select(JobFileRow.job_id)
        .join(JobRow, JobRow.id == JobFileRow.job_id)
        .where(JobFileRow.file_id == file_id, JobFileRow.removed_at.is_(None), visible_to(person))
        .limit(1)
    )
    return await session.scalar(query) is not None


async def _may_approve(session: AsyncSession, person: Person, job_id: str) -> bool:
    grant = await session.get(JobGrantRow, (job_id, person.id))
    return grant is not None and grant.can_approve
