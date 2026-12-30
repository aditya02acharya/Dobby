"""Accepting the gap a check left, and asking for a check to be made again."""

from fastapi import APIRouter

from dobby.contract import Check, CheckWaiver

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/checks/{check_id}", tags=["checks"])


@router.post("/waive")
async def waive(
    job_id: str,
    check_id: str,
    waiver: CheckWaiver,
    services: ServicesDep,
    person: CurrentPerson,
) -> Check:
    """Accept the gap, with a reason that is shown with the result. It ends when the work changes.

    A finished job is decided again at once.
    """
    return await services.checks.waive(job_id, check_id, waiver.reason, person, also=waiver.also)


@router.post("/rerun")
async def rerun(job_id: str, check_id: str, services: ServicesDep, person: CurrentPerson) -> Check:
    """Make the check again, for example after the sandbox was down. The worker does it."""
    return await services.checks.rerun(job_id, check_id, person)
