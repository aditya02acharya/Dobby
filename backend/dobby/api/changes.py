"""What was changed in a file somebody handed over, and what a delivered project consists of."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.responses import FileResponse, Response

from dobby.contract import CodeChanges, Member, ProjectText

from .deliverables import stored_file
from .dependencies import ServicesDep, job_viewer

router = APIRouter(
    prefix="/jobs/{job_id}/deliverables/{deliverable_id}/versions/{version}",
    tags=["deliverables"],
    dependencies=[Depends(job_viewer)],
)


@router.get("/changes")
async def read_changes(
    job_id: str, deliverable_id: str, version: int, services: ServicesDep
) -> CodeChanges:
    """Line by line. Answers 409 with the code `not_ready` while the files are being compared."""
    return await services.changes.read(job_id, deliverable_id, version)


@router.get("/changes.patch", response_class=FileResponse)
async def download_patch(
    job_id: str,
    deliverable_id: str,
    version: int,
    services: ServicesDep,
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    """The same for `git apply`, in the folder where the person has the file or project."""
    sha = await services.changes.patch(job_id, deliverable_id, version)
    return stored_file(services.blobs, sha, "text/x-diff", if_none_match, "changes.patch")


@router.get("/files")
async def list_files(
    job_id: str, deliverable_id: str, version: int, services: ServicesDep
) -> list[Member]:
    return await services.changes.files(job_id, deliverable_id, version)


@router.get("/files/{path:path}")
async def read_file(
    job_id: str, deliverable_id: str, version: int, path: str, services: ServicesDep
) -> ProjectText:
    """One of them as text. `text` is null for a file that is not text or is very large."""
    return await services.changes.file(job_id, deliverable_id, version, path)
