"""MCP servers people connected, and which of their tools the agent may use."""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    ActionChange,
    Connection,
    ConnectionTool,
    ConnectionToolEdit,
    ConnectionWrite,
    Person,
)
from dobby.core.characters import is_one_line
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.core.ids import new_id
from dobby.sources.addresses import (
    AddressRefused,
    NameNotFound,
    is_link_local,
    read_target,
    resolve,
)
from dobby.sources.library import Sources
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ConnectionRow, ConnectionToolRow
from dobby.tools.base import Tool

from .client import shown_address
from .definitions import GONE, definition_changes
from .servers import Servers, definition_of
from .tools import Proposer, remote_tools


class Connections:
    """The caller has checked that the person may manage connections."""

    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        servers: Servers,
        sources: Sources,
        actions: Proposer,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._servers = servers
        self._sources = sources
        self._actions = actions

    async def everything(self) -> list[Connection]:
        async with self._database.session() as session:
            rows = await session.scalars(select(ConnectionRow).order_by(ConnectionRow.name))
            return [await _view(session, row) for row in rows]

    async def add(self, write: ConnectionWrite, person: Person) -> Connection:
        """Connect a server and list its tools, all of them quarantined.

        Adding the same name and address again replaces the access token and keeps what was
        accepted.
        """
        name, url = write.name.strip(), write.url.strip()
        if not name or not is_one_line(name):
            raise Invalid("A connection needs a name of one line.")
        await _check_address(url)
        if write.token and not (write.token.isascii() and write.token.isprintable()):
            raise Invalid("That access token contains characters a token cannot have.")
        try:
            async with self._database.session() as session:
                row = await session.scalar(
                    select(ConnectionRow).where(ConnectionRow.name == name).with_for_update()
                )
                # A query can hold a key, so it is kept sealed like the token, not in the address.
                address, _, query = url.partition("?")
                if row is None:
                    row = ConnectionRow(
                        id=new_id("con"), name=name, url=address, created_at=self._clock.now()
                    )
                    session.add(row)
                elif row.url != address:
                    raise Conflict(f"There is already a connection called {name}.")
                row.sealed_token = self._servers.seal(row.id, address, write.token, query)
                await self._say(session, person)
        except IntegrityError as error:
            raise Conflict(f"There is already a connection called {name}.") from error
        await self._servers.refresh(row.id)
        return await self._read(row.id)

    async def refresh(self, connection_id: str) -> Connection:
        """List its tools again. A tool whose definition changed goes back into quarantine."""
        await self._servers.refresh(connection_id)
        return await self._read(connection_id)

    async def remove(self, connection_id: str, person: Person) -> None:
        async with self._database.session() as session:
            await session.delete(await _find(session, connection_id))
            await self._say(session, person)

    async def edit_tool(
        self, connection_id: str, name: str, edit: ConnectionToolEdit, person: Person
    ) -> Connection:
        """Accept or withdraw a tool, or say what kind of authority using it takes."""
        async with self._database.session() as session:
            connection = await _find(session, connection_id)
            row = await session.get(ConnectionToolRow, (connection_id, name), with_for_update=True)
            if row is None:
                raise NotFound(f"{connection.name} no longer has a tool called {name}.")
            if row.definition_hash == GONE:
                if edit.accepted is not False:
                    raise Conflict(
                        f"{connection.name} no longer offers {name}. You can only withdraw it."
                    )
                await session.delete(row)  # a person has seen that it is gone
                await self._say(session, person)
                await session.flush()
                return await _view(session, connection)
            if edit.accepted and edit.definition_hash != row.definition_hash:
                raise Conflict(
                    f"The definition of {name} is not the one you were shown. Reload it, read it "
                    "again and then accept it.",
                    definition_hash=row.definition_hash,
                )
            if edit.verb is not None:
                row.verb = edit.verb
            if edit.accepted is not None:
                row.accepted_hash = row.definition_hash if edit.accepted else None
                row.accepted_definition = definition_of(row).content() if edit.accepted else None
                row.accepted_by = person.name if edit.accepted else None
                row.accepted_at = self._clock.now() if edit.accepted else None
            await self._say(session, person)
            await session.flush()
            return await _view(session, connection)

    async def tools(self, job_id: str, *, taken: Collection[str] = ()) -> list[Tool]:  # noqa: ARG002
        """The accepted tools. Those that only read run directly; the rest propose an action.

        Every job is offered the same ones today. Whether it may use them is decided by
        `Tool.available`, from the job's limits. `taken` are the names of the job's other tools:
        one of these gets another name instead of being left out for clashing with them.
        """
        accepted = await self._servers.accepted()
        return remote_tools(accepted, self._servers, self._sources, self._actions, taken=taken)

    async def _read(self, connection_id: str) -> Connection:
        async with self._database.session() as session:
            return await _view(session, await _find(session, connection_id))

    async def _say(self, session: AsyncSession, person: Person) -> None:
        part = {"part": "connections"}
        await self._events.append(session, None, "settings.changed", part, person.name)


async def _check_address(url: str) -> None:
    """A person may connect a server inside their own network: that is often where it is. Only
    addresses where clouds hand out credentials are never one."""
    try:
        target = read_target(url)
        addresses = [target.address] if target.address else await resolve(target.host, target.port)
    except AddressRefused as error:
        raise Invalid(str(error)) from error
    except NameNotFound:
        return  # connecting will say so, and behind a proxy only the proxy may know the name
    if any(is_link_local(address) for address in addresses):
        raise Invalid(f"{target.host} is a link-local address, which cannot be connected.")


async def _find(session: AsyncSession, connection_id: str) -> ConnectionRow:
    row = await session.get(ConnectionRow, connection_id)
    if row is None:
        raise NotFound("That connection is no longer here. Reload the page.")
    return row


async def _view(session: AsyncSession, row: ConnectionRow) -> Connection:
    tools = await session.scalars(
        select(ConnectionToolRow)
        .where(ConnectionToolRow.connection_id == row.id)
        .order_by(ConnectionToolRow.name)
    )
    return Connection(
        id=row.id,
        name=row.name,
        url=shown_address(row.url),
        status=row.status,
        status_detail=row.status_detail,
        tools=[_tool_view(tool) for tool in tools],
    )


def _tool_view(row: ConnectionToolRow) -> ConnectionTool:
    definition = definition_of(row)
    before = row.accepted_definition if row.changed else None
    changes = definition_changes(before, definition.content()) if before else []
    if row.definition_hash == GONE:
        changes = [ActionChange(field="tool", before="offered", after="no longer offered")]
    return ConnectionTool(
        name=row.name,
        description=row.description,
        verb=row.verb,
        accepted=row.accepted,
        changed=row.changed,
        changes=changes,
        definition_hash=row.definition_hash,
        input_schema=row.input_schema,
        claims=definition.claims,
    )
