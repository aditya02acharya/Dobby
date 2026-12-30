"""The action of using another system's tool that changes something there."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from dobby.connections.problems import NoAnswer, ToolNotUsable
from dobby.connections.results import result_text
from dobby.connections.servers import AcceptedTool, Servers
from dobby.contract import Verb
from dobby.core.canonical import canonical_json, fingerprint
from dobby.core.characters import show_hidden
from dobby.core.config import Settings
from dobby.core.errors import DobbyError, Invalid

from .addresses import hosts_in, remarks
from .executors import CANNOT_TELL, EffectFailed, EffectUnknown, Order, Prepared, Verification
from .requests import read_request

_LARGEST = 200_000  # bytes
_LONGEST_RECEIPT = 1_000


class McpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpExecutor:
    tool = "mcp"

    def __init__(self, servers: Servers, settings: Settings) -> None:
        self._servers = servers
        self._own_domains = settings.own_domains

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:  # noqa: ARG002
        wanted = read_request(McpRequest, request)
        tool = await self._servers.usable(wanted.connection_id, wanted.tool)
        if tool.verb == Verb.INSPECT:
            raise Invalid(f"{wanted.tool} only reads. Use it directly, not as an action.")
        if len(canonical_json(wanted.arguments)) > _LARGEST:
            raise Invalid("The arguments are too large. Send less at a time.")
        return Prepared(
            payload=wanted.model_dump(),
            verb=tool.verb,
            title=f"{wanted.tool} in {tool.connection}",
            destination=tool.address,
            destination_note="; ".join(remarks(hosts_in(tool.address), self._own_domains)),
            preview=_preview(tool, wanted.arguments),
            definition=_definition(tool),
        )

    async def objection(self, order: Order) -> str | None:
        try:
            tool = await self._usable(order)
        except ToolNotUsable as error:
            return error.message
        return _change(tool, order)

    async def execute(self, order: Order) -> str:
        try:
            tool = await self._usable(order)
            if changed := _change(tool, order):  # accepted anew since the last look
                raise ToolNotUsable(changed)
            result = await self._servers.call(tool, order.payload["arguments"], key=order.action_id)
        except NoAnswer as error:
            raise EffectUnknown(error.message) from error
        except DobbyError as error:  # every other one means that nothing was carried out
            raise EffectFailed(error.message) from error
        text = result_text(result)[:_LONGEST_RECEIPT]
        if result.is_error:
            raise EffectFailed(
                f"{tool.connection} says that it did not work. Look there before you try again, in "
                f"case a part of it was done. It said: {text}"
            )
        return f"{tool.connection} answered: {text}"

    async def verify(self, order: Order) -> Verification:  # noqa: ARG002 - MCP has no such question
        return CANNOT_TELL

    async def _usable(self, order: Order) -> AcceptedTool:
        return await self._servers.usable(order.payload["connection_id"], order.payload["tool"])


def _change(tool: AcceptedTool, order: Order) -> str | None:
    if _definition(tool) == order.definition:
        return None
    return (
        f"What {tool.definition.name} does, or the authority it takes, changed after this "
        "was proposed. Propose it again."
    )


def _definition(tool: AcceptedTool) -> str:
    return fingerprint({"hash": tool.hash, "verb": tool.verb, "address": tool.address})


def _preview(tool: AcceptedTool, arguments: dict[str, Any]) -> str:
    shown = json.dumps(arguments, indent=2, ensure_ascii=False)
    return f"{tool.definition.name} in {tool.connection}\n{show_hidden(shown)}"
