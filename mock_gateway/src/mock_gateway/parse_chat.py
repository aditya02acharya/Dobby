"""Read a /v1/chat/completions body into a ModelRequest."""

from typing import Any

from .errors import bad_request
from .parse_body import (
    field,
    join_content,
    objects,
    read_limit,
    read_output,
    read_tool,
    read_tool_choice,
)
from .request import Message, ModelRequest, Tool, ToolCall

ROLES = {"system", "developer", "user", "assistant", "tool"}


def parse_chat(body: dict[str, Any]) -> ModelRequest:
    messages = objects(body, "messages")
    if not messages:
        raise bad_request("'messages' must be a non-empty array.", "messages")
    reasoning = field(body, "reasoning", dict) or {}
    return ModelRequest(
        wire="chat",
        model=field(body, "model", str) or "",
        messages=tuple(_message(item, index) for index, item in enumerate(messages)),
        tools=tuple(_tool(item) for item in objects(body, "tools")),
        tool_choice=read_tool_choice(body.get("tool_choice"), nested=True),
        parallel_calls=body.get("parallel_tool_calls") is not False,
        output=read_output(field(body, "response_format", dict), "response_format", nested=True),
        stream=bool(body.get("stream")),
        effort=field(body, "reasoning_effort", str) or field(reasoning, "effort", str),
        max_output=read_limit(body, "max_completion_tokens", "max_tokens"),
        session_id=field(body, "session_id", str) or "",
        raw=body,
    )


def _message(item: dict[str, Any], index: int) -> Message:
    where = f"messages.[{index}]"
    role = item.get("role")
    if role not in ROLES:
        raise bad_request(f"Invalid value for '{where}.role': {role!r}.", f"{where}.role")
    text, images = join_content(item.get("content"), f"{where}.content")
    if item.get("content") is None and role != "assistant":
        raise bad_request(f"Missing required parameter: '{where}.content'.", f"{where}.content")
    calls = objects(item, "tool_calls", f"{where}.")
    details = objects(item, "reasoning_details", f"{where}.")
    sealed = (d.get("data") for d in details if d.get("type") == "reasoning.encrypted")
    return Message(
        role="system" if role == "developer" else role,
        text=text,
        tool_calls=tuple(_tool_call(call, where) for call in calls),
        call_id=field(item, "tool_call_id", str, f"{where}.") or "",
        images=images,
        sealed=tuple(data for data in sealed if isinstance(data, str)),
    )


def _tool_call(call: dict[str, Any], where: str) -> ToolCall:
    call_id = field(call, "id", str, f"{where}.tool_calls.")
    function = field(call, "function", dict, f"{where}.tool_calls.") or {}
    name = field(function, "name", str, f"{where}.tool_calls.function.")
    arguments = field(function, "arguments", str, f"{where}.tool_calls.function.")
    if not call_id or not name or arguments is None:
        raise bad_request(
            f"Each entry of '{where}.tool_calls' needs an id, a function name and "
            "function arguments as a JSON string.",
            f"{where}.tool_calls",
        )
    return ToolCall(name, arguments, call_id)


def _tool(item: dict[str, Any]) -> Tool:
    function = field(item, "function", dict, "tools.")
    if item.get("type") != "function" or function is None:
        raise bad_request("Each entry of 'tools' needs type 'function' and a function.", "tools")
    return read_tool(function)
