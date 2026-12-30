from collections.abc import Callable
from typing import Any

import pytest

from dobby.contract import Permission, StrandRole, Verb
from dobby.engine.assembly import built_in_tools
from dobby.services import Services
from dobby.store.tables import JobRow, StrandRow
from dobby.tools.base import Tool, ToolContext, ToolResult
from tests.support.limits import limits
from tests.support.rows import job_row

type Use = Callable[..., Any]


@pytest.fixture
async def job(services: Services) -> JobRow:
    async with services.database.session() as session:
        row = job_row(request="How many buses are electric?")
        session.add(row)
        await session.flush()
        strand = StrandRow(
            id="str_1",
            job_id=row.id,
            role=StrandRole.LEAD,
            title="Lead",
            model=row.model,
            created_at=services.clock.now(),
        )
        session.add(strand)
    return row


@pytest.fixture
def context(job: JobRow) -> Callable[..., ToolContext]:
    def make(call_id: str = "tcl_1", **changes: Any) -> ToolContext:
        role = changes.pop("role", StrandRole.LEAD)
        permissions = changes.pop("permissions", dict.fromkeys(Verb, Permission.ALLOW))
        allowed = limits(permissions=permissions, **changes)
        return ToolContext(job.id, "str_1", role, allowed, call_id=call_id)

    return make


@pytest.fixture
def tools(services: Services) -> dict[str, Tool]:
    return {tool.name: tool for tool in built_in_tools(services)}


@pytest.fixture
def use(tools: dict[str, Tool], context: Callable[..., ToolContext]) -> Use:
    """Call a tool the way the engine does. Each call is a new one unless `call_id` says so."""
    count = iter(range(1, 1_000))

    async def call(tool_name: str, /, *, call_id: str = "", **arguments: Any) -> ToolResult:
        tool = tools[tool_name]
        ctx = context(call_id or f"tcl_{next(count)}")
        return await tool(ctx, tool.schema.model_validate(arguments))

    return call
