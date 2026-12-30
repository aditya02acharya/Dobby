"""Tools that people relied on and that are not what they accepted any more."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Attention
from dobby.store.tables import ConnectionRow, ConnectionToolRow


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
            text=f"{connection.name} changed its tool “{tool.name}”, so it is switched off.",
            detail="Compare the new definition with the one that was accepted. Then accept it, or "
            "leave it off.",
            blocking=False,
            since=tool.seen_at,
        )
        for connection, tool in await session.execute(query)
    ]
