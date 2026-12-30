"""Deciding on actions, and saying what became of one."""

from fastapi import APIRouter
from pydantic import Field

from dobby.contract import Action, ActionDecision, Contract
from dobby.core.errors import NotFound

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/actions/{action_id}", tags=["actions"])


class ActionResolution(Contract):
    happened: bool
    note: str = Field(default="", max_length=4_000)


@router.post("/decision")
async def decide(
    job_id: str,
    action_id: str,
    decision: ActionDecision,
    services: ServicesDep,
    person: CurrentPerson,
) -> Action:
    """Approve or refuse exactly what was shown. 409 if that is no longer what would happen."""
    await _require_same_job(services, job_id, action_id)
    return await services.actions.decide(action_id, decision, person)


@router.post("/resolve")
async def resolve(
    job_id: str,
    action_id: str,
    resolution: ActionResolution,
    services: ServicesDep,
    person: CurrentPerson,
) -> Action:
    """Say whether an action happened when Dobby could not find out."""
    await _require_same_job(services, job_id, action_id)
    settled = await services.actions.resolve(
        action_id, resolution.happened, resolution.note, person
    )
    await services.gate.reconsider(job_id)  # a finished job may have waited for nothing else
    return settled


async def _require_same_job(services: ServicesDep, job_id: str, action_id: str) -> None:
    if await services.actions.job_of(action_id) != job_id:
        raise NotFound("There is no such action, or you may not see it.")
