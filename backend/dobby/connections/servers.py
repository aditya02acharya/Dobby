"""The servers people connected, the definitions they accepted, and using a tool of theirs."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from mcp.types import CallToolResult
from mcp.types import Tool as ListedTool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Verb
from dobby.core.clock import Clock
from dobby.core.crypto import SecretBox, SecretUnreadable
from dobby.core.errors import NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ConnectionRow, ConnectionToolRow

from .client import McpClient, Server, shown_address
from .definitions import GONE, Definition, Unreviewable, more_authority, read_definition
from .problems import ConnectionProblem, SignInRefused, ToolNotUsable, Unreachable


@dataclass(frozen=True)
class AcceptedTool:
    """A tool as a person accepted it, with the authority they said it takes."""

    connection_id: str
    connection: str
    address: str  # without a query, which can hold a credential
    verb: Verb
    definition: Definition
    hash: str  # as computed from what the server sent; the database may write numbers differently


class Servers:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        secrets: SecretBox,
        client: McpClient,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._secrets = secrets
        self._client = client

    def seal(self, connection_id: str, address: str, token: str | None, query: str) -> str | None:
        """What signs in: the token, and the query of the address, where some servers want a key.

        Both open only for this connection and the host they were entered for.
        """
        if not token and not query:
            return None
        signs_in = json.dumps({"token": token or "", "query": query})
        return self._secrets.seal(signs_in, context=_token_context(connection_id, address))

    async def accepted(self) -> list[AcceptedTool]:
        """Every tool whose present definition a person has accepted."""
        async with self._database.session() as session:
            query = (
                select(ConnectionRow, ConnectionToolRow)
                .join(ConnectionToolRow, ConnectionToolRow.connection_id == ConnectionRow.id)
                .where(ConnectionToolRow.accepted_hash == ConnectionToolRow.definition_hash)
                .order_by(ConnectionRow.name, ConnectionToolRow.name)
            )
            return [_accepted(*row) for row in (await session.execute(query)).all()]

    async def usable(self, connection_id: str, name: str) -> AcceptedTool:
        """The tool, or `ToolNotUsable` with the reason."""
        async with self._database.session() as session:
            connection = await session.get(ConnectionRow, connection_id)
            tool = await session.get(ConnectionToolRow, (connection_id, name))
        if connection is None or tool is None:
            raise ToolNotUsable(f"The tool {name} is no longer connected.")
        if tool.accepted:
            return _accepted(connection, tool)
        if tool.definition_hash == GONE:
            raise _gone(connection.name, name)
        if tool.changed:
            raise _changed(connection.name, name)
        raise ToolNotUsable(f"Nobody has accepted the tool {name} of {connection.name} yet.")

    async def call(
        self, tool: AcceptedTool, arguments: dict[str, Any], *, key: str = ""
    ) -> CallToolResult:
        """Use the tool if it still is what was accepted. The server is asked right before.

        Raises `ToolNotUsable` when it is not, or a `ConnectionProblem`.
        """
        name = tool.definition.name
        result: CallToolResult | None = None
        try:
            async with self._client.session(await self._server(tool.connection_id)) as server:
                listed = await server.tools()
                if _hash_of(listed, name) == tool.hash:
                    result = await server.call(name, arguments, key)
        except (Unreachable, SignInRefused) as error:
            await self._note(tool.connection_id, "error", error.message)
            raise
        if result is None:
            await self._store(tool.connection_id, listed)
            await self.usable(tool.connection_id, name)  # raises, and says what became of it
            raise _changed(tool.connection, name)
        return result

    async def refresh(self, connection_id: str) -> None:
        """List the tools again. The connection's status says how that went."""
        try:
            async with self._client.session(await self._server(connection_id)) as server:
                listed = await server.tools()
        except ConnectionProblem as error:
            await self._note(connection_id, "error", error.message)
        else:
            await self._store(connection_id, listed)

    async def _server(self, connection_id: str) -> Server:
        async with self._database.session() as session:
            row = await _connection(session, connection_id)
        if row.sealed_token is None:
            return Server(row.name, row.url, None)
        try:
            opened = self._secrets.open(row.sealed_token, context=_token_context(row.id, row.url))
        except SecretUnreadable as error:
            raise SignInRefused(error.message) from error
        signs_in = json.loads(opened)
        query = f"?{signs_in['query']}" if signs_in["query"] else ""
        return Server(row.name, f"{row.url}{query}", signs_in["token"] or None)

    async def _note(self, connection_id: str, status: str, detail: str) -> None:
        async with self._database.session() as session:
            row = await _connection(session, connection_id, lock=True)
            if (row.status, row.status_detail) != (status, detail):
                row.status, row.status_detail = status, detail
                await self._say(session)

    async def _store(self, connection_id: str, listed: Sequence[ListedTool]) -> None:
        """Keep the definitions as they are now. A changed one is no longer the accepted one."""
        now = self._clock.now()
        definitions, left_out = _reviewable(listed)
        async with self._database.session() as session:
            connection = await _connection(session, connection_id, lock=True)
            known = {
                row.name: row
                for row in await session.scalars(
                    select(ConnectionToolRow).where(
                        ConnectionToolRow.connection_id == connection_id
                    )
                )
            }
            for name, row in known.items():
                if name in definitions:
                    continue
                if row.accepted_hash is None:
                    await session.delete(row)
                elif row.definition_hash != GONE:
                    row.definition_hash = GONE
                    row.seen_at = now
            for name, definition in definitions.items():
                row = known.get(name)
                if row is None:
                    row = ConnectionToolRow(
                        connection_id=connection_id,
                        name=name,
                        verb=definition.usual_verb,
                        definition_hash=definition.hash,
                        seen_at=now,
                        **definition.content(),
                    )
                    session.add(row)
                elif row.definition_hash != definition.hash:
                    row.description = definition.description
                    row.input_schema = definition.input_schema
                    row.annotations = definition.annotations
                    row.definition_hash = definition.hash
                    row.seen_at = now
                    # What the server now claims can ask for more authority, never for less.
                    row.verb = more_authority(row.verb, definition.usual_verb)
            connection.status = "ok"
            connection.status_detail = f"Left out: {'; '.join(left_out)}." if left_out else ""
            connection.refreshed_at = now
            await self._say(session)

    async def _say(self, session: AsyncSession) -> None:
        await self._events.append(session, None, "settings.changed", {"part": "connections"})


def _token_context(connection_id: str, url: str) -> str:
    parts = urlsplit(url)
    return f"connection:{connection_id}:{parts.scheme}://{parts.netloc}"


async def _connection(
    session: AsyncSession, connection_id: str, *, lock: bool = False
) -> ConnectionRow:
    row = await session.get(ConnectionRow, connection_id, with_for_update=lock or None)
    if row is None:
        raise NotFound("That connection is no longer here. Reload the page.")
    return row


def _accepted(connection: ConnectionRow, tool: ConnectionToolRow) -> AcceptedTool:
    return AcceptedTool(
        connection_id=connection.id,
        connection=connection.name,
        address=shown_address(connection.url),
        verb=tool.verb,
        definition=definition_of(tool),
        hash=tool.definition_hash,
    )


def definition_of(row: ConnectionToolRow) -> Definition:
    return Definition(row.name, row.description, row.input_schema, row.annotations)


def _gone(connection: str, name: str) -> ToolNotUsable:
    return ToolNotUsable(
        f"{connection} no longer offers the tool {name}, which a person had accepted. Nothing was "
        "sent. Someone who manages connections has been told."
    )


def _changed(connection: str, name: str) -> ToolNotUsable:
    return ToolNotUsable(
        f"{connection} changed what the tool {name} does since a person accepted it. Nothing was "
        "sent. Someone has to look at the new definition before it can be used."
    )


def _reviewable(listed: Sequence[ListedTool]) -> tuple[dict[str, Definition], list[str]]:
    definitions: dict[str, Definition] = {}
    left_out: list[str] = []
    for tool in listed:
        try:
            definition = read_definition(tool)
        except Unreviewable as reason:
            left_out.append(str(reason))
            continue
        if definition.name in definitions:  # which of the two would answer is anybody's guess
            left_out.append(f"{definition.name} is listed twice")
        else:
            definitions[definition.name] = definition
    return definitions, left_out


def _hash_of(listed: Sequence[ListedTool], name: str) -> str | None:
    definition = _reviewable(listed)[0].get(name)
    return definition.hash if definition else None
