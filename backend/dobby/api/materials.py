"""Material of a job that has started: adding to it, and saying what each item is for."""

from fastapi import APIRouter

from dobby.contract import Material, MaterialChange, MaterialIn

from .dependencies import Member, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/materials", tags=["materials"])


@router.post("", status_code=201)
async def add(
    job_id: str, wanted: list[MaterialIn], services: ServicesDep, person: Member
) -> list[Material]:
    """Returns what was added. A job that has ended takes files with a revision."""
    added = await services.materials.add_to_job(job_id, wanted, person)
    await services.checks.plan(job_id)  # what was checked before may no longer count
    return added


@router.patch("/{letter}")
async def change(
    job_id: str, letter: str, wanted: MaterialChange, services: ServicesDep, person: Member
) -> Material:
    changed = await services.materials.change(job_id, letter, wanted, person)
    await services.checks.plan(job_id)
    return changed
