"""Reading, correcting and forgetting what is remembered."""

from fastapi import APIRouter

from dobby.contract import Memory, MemoryRevert, MemoryVersion, MemoryWrite

from .dependencies import CurrentPerson, Member, ServicesDep

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("")
async def list_memories(services: ServicesDep, person: CurrentPerson) -> list[Memory]:
    return await services.memories.visible(person)


@router.post("", status_code=201)
async def add_memory(write: MemoryWrite, services: ServicesDep, person: Member) -> Memory:
    return await services.memories.add(write, person)


@router.put("/{memory_id}")
async def change_memory(
    memory_id: str, write: MemoryWrite, services: ServicesDep, person: Member
) -> Memory:
    return await services.memories.change(memory_id, write, person)


@router.delete("/{memory_id}", status_code=204)
async def remove_memory(memory_id: str, services: ServicesDep, person: Member) -> None:
    await services.memories.remove(memory_id, person)


@router.get("/{memory_id}/versions")
async def list_versions(
    memory_id: str, services: ServicesDep, person: CurrentPerson
) -> list[MemoryVersion]:
    return await services.memories.versions(memory_id, person)


@router.post("/{memory_id}/revert")
async def revert_memory(
    memory_id: str, revert: MemoryRevert, services: ServicesDep, person: Member
) -> Memory:
    return await services.memories.revert(memory_id, revert.version, person)


@router.post("/{memory_id}/trial", status_code=202)
async def try_memory(memory_id: str, services: ServicesDep, person: Member) -> Memory:
    return await services.trials.start(memory_id, person)
