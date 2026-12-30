"""The first page."""

from fastapi import APIRouter
from pydantic import AwareDatetime

from dobby.contract import Desk

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(tags=["desk"])


@router.get("/desk")
async def read_desk(services: ServicesDep, person: CurrentPerson) -> Desk:
    return await services.desks.read(person)


@router.post("/desk/seen")
async def mark_seen(
    services: ServicesDep, person: CurrentPerson, at: AwareDatetime | None = None
) -> Desk:
    """The person has seen what changed up to `at`, which is `Desk.at` of the desk they looked at.
    What arrived later stays new."""
    await services.desks.seen(person, at)
    return await services.desks.read(person)


@router.post("/notices/{notice_id}/read")
async def read_notice(notice_id: str, services: ServicesDep, person: CurrentPerson) -> Desk:
    await services.desks.read_notice(notice_id, person)
    return await services.desks.read(person)
