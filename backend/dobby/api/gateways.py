"""Setting up the gateways that models are reached through."""

from fastapi import APIRouter

from dobby.contract import Gateway, GatewayPreset, GatewayWrite, PastedSecret, SecretGuess
from dobby.gateway.recognise import recognise

from .dependencies import CurrentPerson, Owner, ServicesDep

router = APIRouter(prefix="/gateways", tags=["gateways"])


@router.get("/presets")
async def list_presets(services: ServicesDep, _: CurrentPerson) -> list[GatewayPreset]:
    return await services.gateways.presets()


@router.post("/recognise")
async def recognise_secret(pasted: PastedSecret, _: Owner) -> SecretGuess:
    """What a pasted text seems to be, by its form. It is not stored, logged or sent anywhere."""
    return recognise(pasted.text.get_secret_value())


@router.get("")
async def list_gateways(services: ServicesDep, _: CurrentPerson) -> list[Gateway]:
    return await services.gateways.all()


@router.post("", status_code=201)
async def add_gateway(write: GatewayWrite, services: ServicesDep, owner: Owner) -> Gateway:
    """A gateway that cannot be reached is stored too. Its status says what is wrong."""
    return await services.gateways.add(write, owner)


@router.put("/{gateway_id}")
async def change_gateway(
    gateway_id: str, write: GatewayWrite, services: ServicesDep, owner: Owner
) -> Gateway:
    return await services.gateways.change(gateway_id, write, owner)


@router.delete("/{gateway_id}", status_code=204)
async def remove_gateway(gateway_id: str, services: ServicesDep, owner: Owner) -> None:
    await services.gateways.remove(gateway_id, owner)


@router.post("/{gateway_id}/refresh")
async def refresh_gateway(gateway_id: str, services: ServicesDep, _: Owner) -> Gateway:
    return await services.gateways.refresh(gateway_id)
