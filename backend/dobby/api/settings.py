"""Reading and changing what the organisation agreed."""

from fastapi import APIRouter

from dobby.contract import Settings

from .dependencies import CurrentPerson, Owner, ServicesDep

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
async def read_settings(services: ServicesDep, _: CurrentPerson) -> Settings:
    return await services.preferences.get()


@router.put("")
async def change_settings(settings: Settings, services: ServicesDep, owner: Owner) -> Settings:
    return await services.preferences.put(settings, owner.name)
