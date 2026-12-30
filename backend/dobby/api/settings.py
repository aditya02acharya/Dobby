"""Reading and changing what the organisation agreed."""

from fastapi import APIRouter

from dobby.contract import Settings
from dobby.core.errors import Invalid
from dobby.jobs.models import ModelChoices
from dobby.services import Services

from .dependencies import CurrentPerson, Owner, ServicesDep

router = APIRouter(prefix="/settings", tags=["settings"])

_ROLES = {
    "default_model": "usual model",
    "review_model": "review model",
    "small_model": "model for small tasks",
}


@router.get("")
async def read_settings(services: ServicesDep, _: CurrentPerson) -> Settings:
    return await services.preferences.get()


@router.put("")
async def change_settings(settings: Settings, services: ServicesDep, owner: Owner) -> Settings:
    await _require_chosen_models(services, settings)
    return await services.preferences.put(settings, owner.name)


async def _require_chosen_models(services: Services, wanted: Settings) -> None:
    """Only those that change: a model that has gone since must not hold up other settings."""
    present = await services.preferences.get()
    choices = ModelChoices(services.models)
    for role, name in _ROLES.items():
        ref = getattr(wanted, role)
        if ref is None or ref == getattr(present, role):
            continue
        try:
            await choices.require_usable(ref, wanted)
        except Invalid as error:
            raise Invalid(f"The {name} was not changed. {error.message}", field=role) from error
