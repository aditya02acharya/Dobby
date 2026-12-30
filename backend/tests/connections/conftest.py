"""A tracker that lists and closes issues, connected but with nothing accepted yet."""

from functools import partial

import pytest
from mcp.types import ToolAnnotations

from dobby.contract import Connection, ConnectionToolEdit, ConnectionWrite, Person, StrandRole
from dobby.services import Services
from dobby.store.tables import StrandRow
from tests.support.mcp import McpSite, running_mcp_server
from tests.support.rows import MOMENT, job_row

READS = ToolAnnotations(read_only_hint=True)
CHANGES = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)


@pytest.fixture
def tracker():
    with running_mcp_server() as site:

        @site.server.tool(annotations=READS)
        def find_issues(text: str) -> str:
            """Find issues that contain a text."""
            return f"#7 {text} is broken"

        @site.server.tool(annotations=CHANGES)
        def close_issue(number: int) -> str:
            """Close an issue."""
            site.closed.append(number)
            return f"Issue {number} is closed"

        yield site


@pytest.fixture
async def owner(services: Services) -> Person:
    [owner, *_] = await services.people.everyone()
    return owner


@pytest.fixture
async def connected(services: Services, tracker: McpSite, owner: Person) -> Connection:
    write = ConnectionWrite(name="Tracker", url=tracker.url)
    return await services.connections.add(write, owner)


@pytest.fixture
def accept(services: Services, connected: Connection, owner: Person):
    return partial(accept_tool, services, connected.id, owner)


async def accept_tool(services, connection_id, owner, name, verb=None) -> Connection:
    everything = {each.id: each for each in await services.connections.everything()}
    tool = tool_of(everything[connection_id], name)
    edit = ConnectionToolEdit(accepted=True, verb=verb, definition_hash=tool.definition_hash)
    return await services.connections.edit_tool(connection_id, name, edit, owner)


def tool_of(connection: Connection, name: str):
    return {tool.name: tool for tool in connection.tools}[name]


@pytest.fixture
async def job(services: Services) -> str:
    async with services.database.session() as session:
        row = job_row()
        strand = StrandRow(
            id="str_1",
            job_id=row.id,
            role=StrandRole.LEAD,
            title="Lead",
            model=row.model,
            created_at=MOMENT,
        )
        session.add_all([row, strand])
    return row.id
