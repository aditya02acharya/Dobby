"""Uploading files and getting them back."""

from fastapi import APIRouter, UploadFile
from fastapi.responses import FileResponse

from dobby.contract import FileInfo, Role
from dobby.core.errors import Forbidden
from dobby.organisation.access import require_file

from .dependencies import CurrentPerson, Member, ServicesDep

router = APIRouter(prefix="/files", tags=["files"])


@router.post("", status_code=201)
async def upload(file: UploadFile, services: ServicesDep, person: Member) -> FileInfo:
    return await services.files.intake(file.filename or "file", await file.read(), person.id)


@router.get("/{file_id}")
async def read_info(file_id: str, services: ServicesDep, person: CurrentPerson) -> FileInfo:
    async with services.database.session() as session:
        return FileInfo.model_validate(await require_file(session, person, file_id))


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
