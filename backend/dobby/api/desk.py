"""The first page."""

from fastapi import APIRouter

from dobby.contract import Desk

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(tags=["desk"])


@router.get("/desk")
async def read_desk(services: ServicesDep, person: CurrentPerson) -> Desk:
    return await services.desks.read(person)


@router.post("/desk/seen")
async def mark_seen(services: ServicesDep, person: CurrentPerson) -> Desk:
    """The person has seen what changed. The list starts again from here."""
    await services.desks.seen(person)
    return await services.desks.read(person)


@router.post("/notices/{notice_id}/read")
async def read_notice(notice_id: str, services: ServicesDep, person: CurrentPerson) -> Desk:
    await services.desks.read_notice(notice_id, person)
    return await services.desks.read(person)
