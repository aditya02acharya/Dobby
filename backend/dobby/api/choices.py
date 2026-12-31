"""What a person can do about a choice that Dobby set out."""

from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from dobby.contract import Choice, ImportanceChange

from .dependencies import CurrentPerson, ServicesDep, job_viewer

router = APIRouter(prefix="/jobs/{job_id}/choices/{choice_id}", tags=["jobs"])
_WORKBOOK = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.patch("")
async def set_importance(
    job_id: str,
    choice_id: str,
    change: ImportanceChange,
    services: ServicesDep,
    person: CurrentPerson,
) -> Choice:
    """How much one thing counts, in this person's name. Computed at once, without a model."""
    return await services.choices.set_importance(job_id, choice_id, change, person)


@router.get("/workbook", response_class=Response, dependencies=[Depends(job_viewer)])
async def download_workbook(job_id: str, choice_id: str, services: ServicesDep) -> Response:
    """The same choice in cells, with formulas that go on weighing it when a value is changed."""
    name, data = await services.choice_reader.workbook(job_id, choice_id)
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    return Response(data, media_type=_WORKBOOK, headers=headers)
