"""What later jobs go by: reading, correcting, sharing and forgetting it."""

from fastapi import APIRouter

from dobby.contract import Kept, KeptRevert, KeptVersion, KeptWrite, SuggestionAnswer

from .dependencies import CurrentPerson, Member, Owner, ServicesDep

router = APIRouter(tags=["kept"])


@router.get("/kept")
async def list_kept(services: ServicesDep, person: CurrentPerson) -> list[Kept]:
    return await services.kept.visible(person)


@router.post("/kept", status_code=201)
async def keep(write: KeptWrite, services: ServicesDep, person: Member) -> Kept:
    return await services.kept.keep(write, person)


@router.put("/kept/{kept_id}")
async def change_kept(
    kept_id: str, write: KeptWrite, services: ServicesDep, person: Member
) -> Kept:
    return await services.kept.change(kept_id, write, person)


@router.delete("/kept/{kept_id}", status_code=204)
async def forget(kept_id: str, services: ServicesDep, person: Member) -> None:
    await services.kept.forget(kept_id, person)


@router.get("/kept/{kept_id}/versions")
async def list_versions(
    kept_id: str, services: ServicesDep, person: CurrentPerson
) -> list[KeptVersion]:
    return await services.kept.versions(kept_id, person)


@router.post("/kept/{kept_id}/revert")
async def revert_kept(
    kept_id: str, revert: KeptRevert, services: ServicesDep, person: Member
) -> Kept:
    return await services.kept.revert(kept_id, revert.version, person)


@router.post("/kept/{kept_id}/offer", status_code=202)
async def offer(kept_id: str, services: ServicesDep, person: Member) -> Kept:
    """For everybody's jobs. The worker tries it, and then an owner decides."""
    return await services.kept.offer(kept_id, person)


@router.delete("/kept/{kept_id}/offer", status_code=204)
async def withdraw(kept_id: str, services: ServicesDep, person: Member) -> None:
    await services.kept.withdraw(kept_id, person)


@router.post("/kept/{kept_id}/share")
async def share(kept_id: str, services: ServicesDep, owner: Owner) -> Kept:
    return await services.kept.share(kept_id, owner)


@router.delete("/kept/{kept_id}/share")
async def unshare(kept_id: str, services: ServicesDep, owner: Owner) -> Kept:
    return await services.kept.unshare(kept_id, owner)


@router.delete("/jobs/{job_id}/kept/{kept_id}", status_code=204)
async def not_here(job_id: str, kept_id: str, services: ServicesDep, person: Member) -> None:
    """Later jobs go by it as before."""
    await services.kept_in_jobs.drop(job_id, kept_id, person)


@router.post("/jobs/{job_id}/suggestion", status_code=204)
async def answer_suggestion(
    job_id: str, answer: SuggestionAnswer, services: ServicesDep, person: Member
) -> None:
    await services.suggesting.answer(job_id, person, keep=answer.keep)
