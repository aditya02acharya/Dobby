"""Work that Dobby repeats or starts by itself."""

from fastapi import APIRouter

from dobby.contract import StandingWork, StandingWrite

from .dependencies import CurrentPerson, Member, ServicesDep

router = APIRouter(prefix="/standing", tags=["standing"])


@router.get("")
async def list_standing(services: ServicesDep, person: CurrentPerson) -> list[StandingWork]:
    return await services.standing.visible(person)


@router.post("", status_code=201)
async def add_standing(write: StandingWrite, services: ServicesDep, person: Member) -> StandingWork:
    return await services.standing.add(write, person)


@router.put("/{standing_id}")
async def change_standing(
    standing_id: str, write: StandingWrite, services: ServicesDep, person: Member
) -> StandingWork:
    return await services.standing.change(standing_id, write, person)


@router.delete("/{standing_id}", status_code=204)
async def remove_standing(standing_id: str, services: ServicesDep, person: Member) -> None:
    await services.standing.remove(standing_id, person)


@router.delete("/{standing_id}/answers/{number}")
async def forget_answer(
    standing_id: str, number: int, services: ServicesDep, person: Member
) -> StandingWork:
    """An answer that was kept for later runs. `number` counts from 1, as they are listed."""
    return await services.standing.forget_answer(standing_id, number, person)


@router.post("/{standing_id}/run")
async def run_standing(standing_id: str, services: ServicesDep, person: Member) -> StandingWork:
    return await services.standing.run_now(standing_id, person)
