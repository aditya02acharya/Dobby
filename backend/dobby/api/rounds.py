"""Reading an earlier round of a job as it was when it ended."""

from fastapi import APIRouter, Depends

from dobby.contract import RoundDetail

from .dependencies import ServicesDep, job_viewer

router = APIRouter(prefix="/jobs/{job_id}/rounds", tags=["rounds"])


@router.get("/{number}", dependencies=[Depends(job_viewer)])
async def read_round(job_id: str, number: int, services: ServicesDep) -> RoundDetail:
    return await services.round_history.detail(job_id, number)
