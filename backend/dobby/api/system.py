"""Whether every part works."""

from fastapi import APIRouter

from dobby.contract import SystemStatus

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(tags=["system"])


@router.get("/system")
async def read_system(services: ServicesDep, _: CurrentPerson) -> SystemStatus:
    return await services.system.read()
