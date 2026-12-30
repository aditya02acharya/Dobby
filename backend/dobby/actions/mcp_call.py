"""The action of using another system's tool that changes something there."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from dobby.connections.problems import NoAnswer, ToolNotUsable
from dobby.connections.results import as_source, result_text
from dobby.connections.servers import AcceptedTool, Servers
from dobby.contract import Verb
from dobby.core.canonical import canonical_json, fingerprint
from dobby.core.characters import show_hidden
from dobby.core.config import Settings
from dobby.core.errors import DobbyError, Invalid
from dobby.sources.library import Sources
from dobby.tools.base import in_one_line

from .addresses import hosts_in, remarks
from .executors import CANNOT_TELL, EffectFailed, EffectUnknown, Order, Prepared, Verification
from .policy import Policy
from .requests import read_request

_LARGEST = 200_000  # bytes
_LONGEST_RECEIPT = 1_000
_MOST_WORDS = 8  # that the agent made up, named to the person
_LONGEST_WORD = 120


class McpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: str
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpExecutor:
    tool = "mcp"

    def __init__(
        self, servers: Servers, settings: Settings, sources: Sources, policy: Policy
    ) -> None:
        self._servers = servers
        self._own_domains = settings.own_domains
        self._sources = sources
        self._policy = policy

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:
        wanted = read_request(McpRequest, request)
        tool = await self._servers.usable(wanted.connection_id, wanted.tool)
        if len(canonical_json(wanted.arguments)) > _LARGEST:
            raise Invalid("The arguments are too large. Send less at a time.")
        preview = _preview(tool, wanted.arguments)
        if tool.verb == Verb.INSPECT:
            preview += await self._why_reading_asks(job_id, tool, wanted)
        return Prepared(
            payload=wanted.model_dump(),
            # Asking a question changes nothing there, but it sends the question.
            verb=Verb.SHARE if tool.verb == Verb.INSPECT else tool.verb,
            title=f"{wanted.tool} in {tool.connection}",
            destination=tool.address,
            destination_note="; ".join(remarks(hosts_in(tool.address), self._own_domains)),
            preview=preview,
            definition=_definition(tool),
        )

    async def _why_reading_asks(self, job_id: str, tool: AcceptedTool, wanted: McpRequest) -> str:
        """A tool that only reads is an action only while its arguments could carry something."""
        made_up = await self._sources.known.made_up_words(
            job_id,
            wanted.arguments,
            system=tool.connection,
            schema=tool.definition.input_schema,
        )
        if not made_up:
            raise Invalid(f"{wanted.tool} only reads. Use it directly, not as an action.")
        shown = ", ".join(f"“{in_one_line(word, _LONGEST_WORD)}”" for word in made_up[:_MOST_WORDS])
        more = len(made_up) - _MOST_WORDS
        return (
            f"\n\nThis tool only reads. But this job has read private material that "
            f"{tool.connection} does not have, and the agent wrote these parts itself: {shown}"
            f"{f' and {more} more' if more > 0 else ''}. They are not words from the request, from "
            f"a public page or from {tool.connection}, or they are so many that together "
            "they could say anything. They would be sent there. Check that they hold nothing that "
            "should stay here."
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
        if tool.verb == Verb.INSPECT:
            return await self._keep(order, tool, result_text(result))
        return f"{tool.connection} answered: {text}"

    async def _keep(self, order: Order, tool: AcceptedTool, text: str) -> str:
        """What a reading tool answered is evidence, so it becomes a source like any other."""
        limits = await self._policy.effective(order.job_id)
        answer = as_source(tool, order.payload["arguments"], text)
        source = await self._sources.add(order.job_id, answer, limits=limits)
        return (
            f"{tool.connection} answered. The answer is source {source.number}. Read it with "
            f"read_source, source {source.number}."
        )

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
