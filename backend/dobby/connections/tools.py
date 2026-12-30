"""Accepted tools of other systems, in the shape the engine offers to the model."""

import re
from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel

from dobby.contract import Action, ActionStatus, Permission, SourceKind, Verb
from dobby.sources.domains import refusal
from dobby.sources.library import NewSource, Sources
from dobby.tools.base import (
    RemoteArguments,
    Tool,
    ToolContext,
    ToolResult,
    outside,
    remote_schema,
)

from .results import result_text
from .servers import AcceptedTool, Servers

_LONGEST_NAME = 64
_FIRST_READ = 12_000  # characters


class Proposer(Protocol):
    """`actions.Actions`, as far as a tool needs it."""

    async def propose(
        self,
        job_id: str,
        tool: str,
        request: dict[str, Any],
        *,
        strand_id: str | None = None,
        action_id: str | None = None,
    ) -> Action: ...

    async def run(self, action_id: str) -> Action: ...

    def reply(self, action: Action) -> str: ...


class _RemoteTool:
    def __init__(self, name: str, tool: AcceptedTool) -> None:
        self.name = name
        self.verb = tool.verb
        self.description = f"{tool.definition.description}\n(A tool of {tool.connection}.)".strip()
        self.schema: type[BaseModel] = remote_schema(name, tool.definition.input_schema)
        self._tool = tool
        self._title = f"{tool.definition.name} in {tool.connection}"


class ReadingTool(_RemoteTool):
    """Only reads, as a person has said. Its answer becomes a source that claims can cite."""

    effect = False

    def __init__(self, name: str, tool: AcceptedTool, servers: Servers, sources: Sources) -> None:
        super().__init__(name, tool)
        self._servers = servers
        self._sources = sources

    def available(self, ctx: ToolContext) -> bool:
        """What it returns becomes evidence, so the rules about sites apply to its server too."""
        return ctx.limits.permissions.get(self.verb) == Permission.ALLOW and not refusal(
            self._tool.address, ctx.limits
        )

    async def __call__(self, ctx: ToolContext, args: RemoteArguments) -> ToolResult:
        await ctx.say(f"Looking in {self._tool.connection}")
        result = await self._servers.call(self._tool, args.values())
        text = result_text(result)
        if result.is_error:
            await self._sources.mark_read(ctx.job_id, private=True, untrusted=True)
            told = outside(self._tool.connection, text[:_FIRST_READ])
            return ToolResult(f"{self._title} did not work.\n{told}", failed=True)
        source = await self._sources.add(
            ctx.job_id,
            # Private, because it comes from a system that only this organisation's token opens.
            NewSource(kind=SourceKind.TOOL, title=self._title, text=text, private=True),
            limits=ctx.limits,
        )
        label = f"source {source.number}"
        more = (
            f"\nThis is the beginning. Read on with read_source, source {source.number}."
            if len(text) > _FIRST_READ
            else ""
        )
        return ToolResult(
            f"[{label}] {self._title}\n{outside(label, text[:_FIRST_READ])}{more}",
            {"source": source.number, "source_id": source.id},
        )


class ActingTool(_RemoteTool):
    """Has effects elsewhere, so using it is an action that a person may have to approve."""

    effect = True

    def __init__(self, name: str, tool: AcceptedTool, actions: Proposer) -> None:
        super().__init__(name, tool)
        self._actions = actions

    def available(self, ctx: ToolContext) -> bool:
        return ctx.limits.permissions.get(self.verb) != Permission.DENY

    async def __call__(self, ctx: ToolContext, args: RemoteArguments) -> ToolResult:
        await ctx.say(f"Preparing a change in {self._tool.connection}")
        request = {
            "connection_id": self._tool.connection_id,
            "tool": self._tool.definition.name,
            "arguments": args.values(),
        }
        action = await self._actions.propose(
            ctx.job_id,
            "mcp",
            request,
            strand_id=ctx.strand_id,
            action_id=ctx.record_id("act") if ctx.call_id else None,
        )
        if action.status == ActionStatus.APPROVED:
            action = await self._actions.run(action.id)
        return ToolResult(
            self._actions.reply(action),
            {"action_id": action.id, "status": action.status},
            failed=action.status == ActionStatus.FAILED,
            action_id=action.id,
        )


def remote_tools(
    accepted: Sequence[AcceptedTool], servers: Servers, sources: Sources, actions: Proposer
) -> list[Tool]:
    names: set[str] = set()
    tools: list[Tool] = []
    for tool in accepted:
        name = _free_name(f"{tool.connection}_{tool.definition.name}", names)
        names.add(name)
        if tool.verb == Verb.INSPECT:
            tools.append(ReadingTool(name, tool, servers, sources))
        else:
            tools.append(ActingTool(name, tool, actions))
    return tools


def _free_name(wanted: str, taken: set[str]) -> str:
    """Gateways accept letters, digits, `_` and `-`, and at most 64 of them."""
    base = re.sub(r"[^a-z0-9_-]+", "_", wanted.lower()).strip("_")[:_LONGEST_NAME] or "tool"
    name, number = base, 2
    while name in taken:
        ending = f"_{number}"
        name, number = base[: _LONGEST_NAME - len(ending)] + ending, number + 1
    return name
