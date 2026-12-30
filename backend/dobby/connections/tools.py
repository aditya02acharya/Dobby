"""Accepted tools of other systems, in the shape the engine offers to the model."""

import re
from collections.abc import Collection, Sequence
from typing import Any, Protocol

from pydantic import BaseModel

from dobby.contract import Action, ActionStatus, Permission, Verb
from dobby.sources.domains import refusal
from dobby.sources.library import Sources
from dobby.tools.base import (
    RemoteArguments,
    Tool,
    ToolContext,
    ToolResult,
    outside,
    remote_schema,
)

from .problems import CallRefused, NoAnswer
from .results import as_source, result_text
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
        epoch: int | None = None,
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
    """Only reads, as a person has said. Its answer becomes a source that claims can cite.

    What it is asked still goes to the other system. Once the job has read private material from
    elsewhere, words that the agent wrote itself could carry it there, so a person sees them first.
    """

    effect = False

    def __init__(
        self,
        name: str,
        tool: AcceptedTool,
        servers: Servers,
        sources: Sources,
        actions: Proposer,
    ) -> None:
        super().__init__(name, tool)
        self._servers = servers
        self._sources = sources
        self._actions = actions

    def available(self, ctx: ToolContext) -> bool:
        """What it returns becomes evidence, so the rules about sites apply to its server too."""
        return ctx.limits.permissions.get(self.verb) == Permission.ALLOW and not refusal(
            self._tool.address, ctx.limits
        )

    async def __call__(self, ctx: ToolContext, args: RemoteArguments) -> ToolResult:
        made_up = await self._sources.known.made_up_words(
            ctx.job_id,
            args.values(),
            system=self._tool.connection,
            schema=self._tool.definition.input_schema,
        )
        if made_up:
            await ctx.say(f"Preparing a question for {self._tool.connection}")
            return await _propose(self._actions, ctx, self._tool, args)
        await ctx.say(f"Looking in {self._tool.connection}")
        try:
            result = await self._servers.call(self._tool, args.values())
        except CallRefused, NoAnswer:  # these repeat what the server said, and the agent reads it
            await self._sources.mark_read(ctx.job_id, private=True, untrusted=True, epoch=ctx.epoch)
            raise
        text = result_text(result)
        if result.is_error:
            await self._sources.mark_read(ctx.job_id, private=True, untrusted=True, epoch=ctx.epoch)
            told = outside(self._tool.connection, text[:_FIRST_READ])
            return ToolResult(f"{self._title} did not work.\n{told}", failed=True)
        source = await self._sources.add(
            ctx.job_id,
            as_source(self._tool, args.values(), text),
            limits=ctx.limits,
            epoch=ctx.epoch,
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
        return await _propose(self._actions, ctx, self._tool, args)


async def _propose(
    actions: Proposer, ctx: ToolContext, tool: AcceptedTool, args: RemoteArguments
) -> ToolResult:
    request = {
        "connection_id": tool.connection_id,
        "tool": tool.definition.name,
        "arguments": args.values(),
    }
    action = await actions.propose(
        ctx.job_id,
        "mcp",
        request,
        strand_id=ctx.strand_id,
        action_id=ctx.record_id("act") if ctx.call_id else None,
        epoch=ctx.epoch,
    )
    if action.status == ActionStatus.APPROVED:
        action = await actions.run(action.id)
    return ToolResult(
        actions.reply(action),
        {"action_id": action.id, "status": action.status},
        failed=action.status == ActionStatus.FAILED,
        action_id=action.id,
    )


def remote_tools(
    accepted: Sequence[AcceptedTool],
    servers: Servers,
    sources: Sources,
    actions: Proposer,
    *,
    taken: Collection[str] = (),
) -> list[Tool]:
    """`taken` are names that belong to other tools, such as Dobby's own."""
    names = set(taken)
    tools: list[Tool] = []
    for tool in accepted:
        name = _free_name(f"{tool.connection}_{tool.definition.name}", names)
        names.add(name)
        if tool.verb == Verb.INSPECT:
            tools.append(ReadingTool(name, tool, servers, sources, actions))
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
