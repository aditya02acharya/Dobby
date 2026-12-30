"""Read a /v1/responses body into a ModelRequest.

Only the stateless form is accepted, as on OpenRouter and Ollama: the client resends everything.
"""

from dataclasses import replace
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


def parse_responses(body: dict[str, Any]) -> ModelRequest:
    if body.get("previous_response_id"):
        raise bad_request(
            "previous_response_id is not supported. Send the full conversation instead.",
            "previous_response_id",
        )
    if body.get("store"):
        raise bad_request("Only store: false is supported.", "store")
    messages = _messages(body)
    if instructions := field(body, "instructions", str):
        messages.insert(0, Message("system", instructions))
    text = field(body, "text", dict) or {}
    return ModelRequest(
        wire="responses",
        model=field(body, "model", str) or "",
        messages=tuple(messages),
        tools=tuple(_tool(item) for item in objects(body, "tools")),
        tool_choice=read_tool_choice(body.get("tool_choice"), nested=False),
        parallel_calls=body.get("parallel_tool_calls") is not False,
        output=read_output(field(text, "format", dict, "text."), "text.format", nested=False),
        stream=bool(body.get("stream")),
        effort=field(field(body, "reasoning", dict) or {}, "effort", str, "reasoning."),
        max_output=read_limit(body, "max_output_tokens"),
        session_id=field(body, "session_id", str) or "",
        raw=body,
    )


def _messages(body: dict[str, Any]) -> list[Message]:
    if isinstance(body.get("input"), str) and body["input"]:
        return [Message("user", body["input"])]
    items = objects(body, "input")
    if not items:
        raise bad_request("'input' must be a non-empty string or array.", "input")
    messages: list[Message] = []
    sealed: tuple[str, ...] = ()
    for index, item in enumerate(items):
        where = f"input[{index}]"
        kind = item.get("type", "message")
        if kind == "reasoning":
            blob = field(item, "encrypted_content", str, f"{where}.")
            sealed += (blob,) if blob else ()
        elif kind == "function_call":
            _add_call(messages, _call(item, where), sealed)
            sealed = ()
        elif kind == "function_call_output":
            text, images = join_content(item.get("output"), f"{where}.output")
            call_id = field(item, "call_id", str, f"{where}.") or ""
            messages.append(Message("tool", text, call_id=call_id, images=images))
        elif kind == "message":
            message = _message(item, where)
            if message.role == "assistant":
                message, sealed = replace(message, sealed=sealed), ()
            messages.append(message)
        else:
            raise bad_request(f"Unsupported item type {kind!r} at '{where}'.", where)
    return messages


def _message(item: dict[str, Any], where: str) -> Message:
    role = item.get("role")
    if role not in ("system", "developer", "user", "assistant"):
        raise bad_request(f"Invalid value for '{where}.role': {role!r}.", f"{where}.role")
    text, images = join_content(item.get("content"), f"{where}.content")
    return Message("system" if role == "developer" else role, text, images=images)


def _call(item: dict[str, Any], where: str) -> ToolCall:
    call_id, name, arguments = (
        field(item, key, str, f"{where}.") for key in ("call_id", "name", "arguments")
    )
    if not call_id or not name or arguments is None:
        raise bad_request(f"'{where}' needs call_id, name and arguments as a JSON string.", where)
    return ToolCall(name, arguments, call_id)


def _add_call(messages: list[Message], call: ToolCall, sealed: tuple[str, ...]) -> None:
    """Calls are separate items here but belong to one assistant turn."""
    if messages and messages[-1].role == "assistant":
        last = messages[-1]
        messages[-1] = replace(
            last, tool_calls=(*last.tool_calls, call), sealed=last.sealed + sealed
        )
    else:
        messages.append(Message("assistant", "", tool_calls=(call,), sealed=sealed))


def _tool(item: dict[str, Any]) -> Tool:
    if item.get("type") != "function":
        raise bad_request(f"Unsupported tool type {item.get('type')!r}.", "tools")
    return read_tool(item)
