"""Why something in a job is so."""

from fastapi import APIRouter

from dobby.contract import Why

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/why", tags=["jobs"])


@router.get("/{ref}")
async def read_why(job_id: str, ref: str, services: ServicesDep, person: CurrentPerson) -> Why:
    """`ref` is what the job itself uses: "c12" a statement, "l5" a line, "p2" an open point, "B" an
    item of the material, "e417" an event, "limit:budget_usd", or the id of a check or an action."""
    return await services.whys.of(job_id, ref, person)
