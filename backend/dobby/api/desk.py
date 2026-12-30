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
    """The person has seen what had ended by `at`, which is `Desk.at` of the desk they looked at.
    What ended later is unread."""
    await services.desks.seen(person, at)
    return await services.desks.read(person)
