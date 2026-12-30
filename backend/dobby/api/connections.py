"""Connecting other systems and deciding which of their tools may be used."""

from fastapi import APIRouter

from dobby.contract import Connection, ConnectionToolEdit, ConnectionWrite

from .dependencies import Member, Owner, ServicesDep

router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("")
async def list_connections(services: ServicesDep, _: Member) -> list[Connection]:
    return await services.connections.everything()


@router.post("", status_code=201)
async def add_connection(write: ConnectionWrite, services: ServicesDep, owner: Owner) -> Connection:
    """`status` says whether the server could be reached. Its tools wait to be accepted."""
    return await services.connections.add(write, owner)


@router.delete("/{connection_id}", status_code=204)
async def remove_connection(connection_id: str, services: ServicesDep, owner: Owner) -> None:
    await services.connections.remove(connection_id, owner)


@router.post("/{connection_id}/refresh")
async def refresh_connection(connection_id: str, services: ServicesDep, _: Owner) -> Connection:
    return await services.connections.refresh(connection_id)


@router.patch("/{connection_id}/tools/{name:path}")
async def edit_tool(
    connection_id: str,
    name: str,
    edit: ConnectionToolEdit,
    services: ServicesDep,
    owner: Owner,
) -> Connection:
    """To accept a tool, send the `definition_hash` of what the person has read."""
    return await services.connections.edit_tool(connection_id, name, edit, owner)
