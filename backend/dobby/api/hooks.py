"""The address other systems call. Its secret path is the permission: nobody signs in here."""

from typing import Annotated

from fastapi import APIRouter, Header, Request

from dobby.core.errors import TooLarge
from dobby.standing.hooks import MAX_PAYLOAD_BYTES

from .dependencies import ServicesDep

router = APIRouter(prefix="/hooks", tags=["hooks"])


@router.post("/{token}", status_code=202)
async def receive(
    token: str,
    request: Request,
    services: ServicesDep,
    idempotency_key: Annotated[str | None, Header()] = None,
    webhook_id: Annotated[str | None, Header()] = None,
    x_github_delivery: Annotated[str | None, Header()] = None,
    x_gitlab_event_uuid: Annotated[str | None, Header()] = None,
) -> None:
    """Start the work behind this address, once for each delivery id.

    The id comes from the headers that common senders use.
    """
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_PAYLOAD_BYTES:
            raise TooLarge(f"A webhook may bring up to {MAX_PAYLOAD_BYTES // 1024} KB.")
    delivery = webhook_id or x_github_delivery or x_gitlab_event_uuid or idempotency_key
    await services.hooks.receive(token, delivery, bytes(body))
