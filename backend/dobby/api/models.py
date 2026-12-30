"""The models of all gateways. Their names contain slashes, so they are given as `ref`."""

from fastapi import APIRouter

from dobby.contract import ModelEdit, ModelInfo

from .dependencies import CurrentPerson, Member, Owner, ServicesDep

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
async def list_models(
    services: ServicesDep, _: CurrentPerson, q: str = "", gateway: str | None = None
) -> list[ModelInfo]:
    return await services.models.find(q, gateway)


@router.patch("")
async def edit_model(ref: str, edit: ModelEdit, services: ServicesDep, owner: Owner) -> ModelInfo:
    """Fields that are left out stay as they are; null takes back what a person entered.

    Naming a model that its gateway does not list adds it.
    """
    return await services.models.edit(ref, edit, owner)


@router.post("/probe")
async def probe_model(ref: str, services: ServicesDep, _: Member) -> ModelInfo:
    """Tries what the model can do with a few tiny calls, which cost money."""
    return await services.probe.run(ref)
