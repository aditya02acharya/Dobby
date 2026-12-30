"""Small helpers for writing scenarios. See "Add a scenario" in the README."""

import json
from typing import Any

from .reply import Reply
from .request import ModelRequest, ToolCall
from .schema_fill import fill

# Arguments before "/" cannot collide with a tool argument or field of the same name.


def call(request: ModelRequest, tool: str, /, *, yes: bool = False, **arguments: Any) -> ToolCall:
    """A call to an offered tool. Missing required arguments are filled from its schema."""
    offered = request.tool(tool)
    if offered is None:
        names = ", ".join(each.name for each in request.tools) or "none"
        raise LookupError(f"The scenario called {tool!r}, but the tools on offer are: {names}")
    return ToolCall(tool, json.dumps(fill(offered.parameters, arguments, yes=yes)))


def use(request: ModelRequest, tool: str, /, *, say: str = "", **arguments: Any) -> Reply:
    """A turn that makes one tool call. For several, build a Reply from `call(...)` results."""
    return Reply(text=say, calls=(call(request, tool, **arguments),))


def answer(request: ModelRequest, /, *, yes: bool = False, **fields: Any) -> Reply:
    """A structured answer, by whichever route the client asked for it.

    Covers a JSON schema, a forced tool call and plain JSON mode with the same scenario code.
    """
    if request.tool_choice.name:
        return Reply(calls=(call(request, request.tool_choice.name, yes=yes, **fields),))
    schema = request.wanted_schema
    return Reply(text=json.dumps(fields if schema is None else fill(schema, fields, yes=yes)))


def excerpt(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else f"{text[: limit - 1]}…"
