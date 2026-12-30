"""Adding people and giving them roles."""

from fastapi import APIRouter, Request, Response

from dobby.contract import Person, PersonWrite

from .dependencies import CurrentPerson, Owner, ServicesDep
from .session import set_session_cookie

router = APIRouter(prefix="/people", tags=["people"])


@router.get("")
async def list_people(services: ServicesDep, _: CurrentPerson) -> list[Person]:
    return await services.people.everyone()


@router.post("", status_code=201)
async def add_person(write: PersonWrite, services: ServicesDep, owner: Owner) -> Person:
    return await services.people.add(write, owner)


@router.put("/{person_id}")
async def change_person(
    person_id: str,
    write: PersonWrite,
    services: ServicesDep,
    owner: Owner,
    request: Request,
    response: Response,
) -> Person:
    person = await services.people.change(person_id, write, owner)
    if person_id == owner.id and write.passcode:
        # Their sessions just ended, and the first passcode makes signing in necessary at all.
        set_session_cookie(request, response, await services.sessions.start(person_id))
    return person


@router.delete("/{person_id}", status_code=204)
async def remove_person(
    person_id: str, services: ServicesDep, owner: Owner, successor: str | None = None
) -> None:
    """Their unfinished jobs stop and their standing work pauses, unless `successor`, the id of
    another person, takes them over."""
    await services.people.remove(person_id, owner, successor)
