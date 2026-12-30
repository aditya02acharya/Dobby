"""Read an Anthropic /v1/messages body into a ModelRequest."""

import json
from typing import Any

from .errors import bad_request
from .parse_body import field, objects, read_limit
from .request import Message, ModelRequest, OutputFormat, Tool, ToolCall, ToolChoice

KNOWN = {
    "model", "messages", "max_tokens", "system", "tools", "tool_choice", "stream", "thinking",
    "output_config", "metadata", "stop_sequences", "cache_control",
}  # fmt: skip
CHOICES = {"auto": "auto", "none": "none", "any": "required", "tool": "required"}


def parse_messages(body: dict[str, Any]) -> ModelRequest:
    for name in body:
        if name in ("temperature", "top_p", "top_k"):
            raise bad_request(f"{name}: not supported from API version 2026-10-21 on.")
        if name not in KNOWN:
            raise bad_request(f"{name}: Extra inputs are not permitted")
    limit = read_limit(body, "max_tokens")
    if limit is None:
        raise bad_request("max_tokens: Field required")
    turns = objects(body, "messages")
    if not turns or turns[0].get("role") != "user":
        raise bad_request("messages: the first message must have the role user")
    system = "\n\n".join(_text(block, "system") for block in objects(body, "system"))
    messages = [Message("system", system)] if system else []
    for index, turn in enumerate(turns):
        messages += _turn(turn, f"messages.{index}")
    settings = field(body, "output_config", dict) or {}
    return ModelRequest(
        wire="messages",
        model=field(body, "model", str) or "",
        messages=tuple(messages),
        tools=tuple(_tool(tool) for tool in objects(body, "tools")),
        tool_choice=_choice(body),
        parallel_calls=not (body.get("tool_choice") or {}).get("disable_parallel_tool_use"),
        output=_output(settings.get("format")),
        stream=bool(body.get("stream")),
        effort=field(settings, "effort", str),
        max_output=limit,
        raw=body,
    )


def _turn(turn: dict[str, Any], where: str) -> list[Message]:
    """One turn, taken apart: every tool result is a message of its own."""
    role, content = turn.get("role"), turn.get("content")
    if role not in ("user", "assistant"):
        raise bad_request(f"{where}.role: expected user or assistant")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    blocks = objects({"content": content}, "content", f"{where}.")
    if not blocks:
        raise bad_request(f"{where}: must have non-empty content")
    results, texts, calls, images = [], [], [], 0
    for index, block in enumerate(blocks):
        at = f"{where}.content.{index}"
        match block.get("type"):
            case "text":
                texts.append(_text(block, at))
            case "image":
                images += 1
            case "tool_result" if role == "user":
                if texts:
                    raise bad_request(f"{at}: tool_result blocks must come first")
                inner = objects(block, "content", f"{at}.")
                said = "\n".join(_text(b, at) for b in inner if b.get("type") == "text")
                pictures = sum(b.get("type") == "image" for b in inner)
                call_id = field(block, "tool_use_id", str) or ""
                results.append(Message("tool", said, call_id=call_id, images=pictures))
            case "tool_use" if role == "assistant":
                given = field(block, "input", dict)
                if given is None:
                    raise bad_request(f"{at}.input: Field required")
                calls.append(ToolCall(str(block["name"]), json.dumps(given), str(block["id"])))
            case "thinking" | "redacted_thinking" if role == "assistant":
                pass  # the imitation of the provider checks these
            case kind:
                raise bad_request(f"{at}: unexpected block {kind!r} for {role}")
    if texts or calls or images or not results:
        results.append(Message(role, "\n".join(texts), tuple(calls), images=images))
    return results


def _text(block: dict[str, Any], where: str) -> str:
    text = field(block, "text", str, f"{where}.") or ""
    if not text.strip():
        raise bad_request(f"{where}: text content blocks must contain non-whitespace text")
    return text


def _tool(tool: dict[str, Any]) -> Tool:
    schema = field(tool, "input_schema", dict, "tools.")
    if schema is None:
        raise bad_request("tools: input_schema: Field required")
    return Tool(str(tool.get("name")), str(tool.get("description") or ""), schema)


def _choice(body: dict[str, Any]) -> ToolChoice:
    choice = field(body, "tool_choice", dict) or {"type": "auto"}
    if choice.get("type") not in CHOICES:
        raise bad_request("tool_choice.type: expected auto, any, tool or none")
    return ToolChoice(CHOICES[choice["type"]], str(choice.get("name") or ""))  # ty: ignore[invalid-argument-type]


def _output(wanted: Any) -> OutputFormat | None:
    if wanted is None:
        return None
    if wanted.get("type") != "json_schema" or not isinstance(wanted.get("schema"), dict):
        raise bad_request("output_config.format: expected a json_schema with a schema")
    return OutputFormat("json_schema", "output", wanted["schema"], strict=True)
