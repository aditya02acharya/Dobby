"""Handing over files, looking into them and getting them back."""

from collections.abc import AsyncGenerator
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, UploadFile
from fastapi.responses import FileResponse
from starlette.requests import ClientDisconnect

from dobby.contract import Contract, FileInfo, FileOrigin, JobStatus, Peek, Role
from dobby.core.errors import Forbidden, Invalid
from dobby.organisation.access import require_file, require_job, without_hidden_jobs

from .dependencies import CurrentPerson, Member, ServicesDep

router = APIRouter(prefix="/files", tags=["files"])

_CHUNK = 1024 * 1024


class ResultWanted(Contract):
    """A version of a deliverable, to go on from in another job."""

    job_id: str
    deliverable_id: str
    version: int
    format: str = ""  # as for its download; empty: the one that suits it best


@router.put("", status_code=201)
async def send(
    request: Request,
    services: ServicesDep,
    person: Member,
    name: Annotated[str, Query(min_length=1, max_length=1000)],
    how: Literal["uploaded", "pasted", "folder"] = "uploaded",
) -> FileInfo:
    """One file, as the body of the request. `how` says where it comes from; `folder` is a project
    that the web app has packed as a zip."""
    origin = FileOrigin(how=how)
    try:
        return await services.files.receive(name, request.stream(), person.id, origin=origin)
    except ClientDisconnect as error:  # an everyday thing, and no fault to be recorded
        raise Invalid("The file did not arrive whole. Send it again.") from error


@router.post("", status_code=201)
async def upload(file: UploadFile, services: ServicesDep, person: Member) -> FileInfo:
    """The same as a form, for programs that cannot send a file as it is. It may be smaller."""
    return await services.files.receive(file.filename or "file", _pieces(file), person.id)


@router.post("/from-result", status_code=201)
async def take_result(wanted: ResultWanted, services: ServicesDep, person: Member) -> FileInfo:
    """Make a file of something that Dobby delivered, for another job.

    It stays as private, and as doubtful, as the job that it comes from.
    """
    async with services.database.session() as session:
        job = await require_job(session, person, wanted.job_id)
    await services.deliverables.require(job.id, wanted.deliverable_id)
    result = await services.deliverables.export(
        wanted.deliverable_id, wanted.version, wanted.format.lower()
    )
    origin = FileOrigin(
        how="result",
        job_id=job.id,
        job_title=job.title,
        deliverable_id=wanted.deliverable_id,
        version=wanted.version,
        partial=job.status != JobStatus.COMPLETE,
    )
    return await services.files.take_over(
        result.filename,
        result.sha256,
        person.id,
        origin,
        private=job.read_private,
        untrusted=job.read_untrusted,
    )


@router.get("/{file_id}")
async def read_info(file_id: str, services: ServicesDep, person: CurrentPerson) -> FileInfo:
    async with services.database.session() as session:
        file = FileInfo.model_validate(await require_file(session, person, file_id))
        [shown] = await without_hidden_jobs(session, person, [file])
        return shown


@router.get("/{file_id}/peek")
async def peek(file_id: str, services: ServicesDep, person: CurrentPerson) -> Peek:
    """Its beginning: lines, rows, or what is in a project."""
    async with services.database.session() as session:
        file = await require_file(session, person, file_id)
    return await services.files.peek(file)


@router.delete("/{file_id}", status_code=204)
async def delete(file_id: str, services: ServicesDep, person: Member) -> None:
    """Refused while a job uses the file: it goes with the last of them."""
    async with services.database.session() as session:
        file = await require_file(session, person, file_id)
        if person.role != Role.OWNER and file.uploaded_by_id != person.id:
            raise Forbidden("Only the person who added this file or an owner may delete it.")
        await services.files.delete(session, file_id)


@router.get("/{file_id}/content", response_class=FileResponse)
async def download(file_id: str, services: ServicesDep, person: CurrentPerson) -> FileResponse:
    async with services.database.session() as session:
        file = await require_file(session, person, file_id)
    return FileResponse(
        services.blobs.path(file.sha256),
        media_type=file.media_type,
        filename=file.name,  # sent as an attachment, never opened inside our own page
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


async def _pieces(file: UploadFile) -> AsyncGenerator[bytes]:
    while piece := await file.read(_CHUNK):
        yield piece
