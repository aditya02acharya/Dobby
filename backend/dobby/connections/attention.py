"""Tools that people relied on and that are not what they accepted any more."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Attention
from dobby.store.tables import ConnectionRow, ConnectionToolRow

from .definitions import GONE


async def changed_tools(session: AsyncSession) -> list[Attention]:
    """For the desk of those who may manage connections."""
    query = (
        select(ConnectionRow, ConnectionToolRow)
        .join(ConnectionToolRow, ConnectionToolRow.connection_id == ConnectionRow.id)
        .where(ConnectionToolRow.accepted_hash != ConnectionToolRow.definition_hash)
        .order_by(ConnectionToolRow.seen_at)
    )
    return [
        Attention(
            id=f"tool:{connection.id}:{tool.name}",
            kind="tool_change",
            job_id=None,
            job_title="",
            text=_what_happened(connection.name, tool),
            detail=_what_to_do(tool),
            blocking=False,
            since=tool.seen_at,
        )
        for connection, tool in await session.execute(query)
    ]


def _what_happened(connection: str, tool: ConnectionToolRow) -> str:
    if tool.definition_hash == GONE:
        return f"{connection} no longer offers its tool “{tool.name}”, so jobs cannot use it."
    return f"{connection} changed its tool “{tool.name}”, so it is switched off."


def _what_to_do(tool: ConnectionToolRow) -> str:
    if tool.definition_hash == GONE:
        return (
            "If the server brings it back unchanged, it works again. If you no longer need it, "
            "withdraw it under Connections."
        )
    return (
        "Compare the new definition with the one that was accepted. Then accept it, or leave it "
        "off."
    )
