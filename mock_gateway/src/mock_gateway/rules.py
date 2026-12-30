"""Request rules real providers enforce, so that our mistakes fail here and not in production."""

import re
from collections.abc import Iterator
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from .errors import GatewayError, bad_request
from .model import Model
from .request import ModelRequest, Schema
from .schema_fill import follow
from .usage import prompt_tokens

TOOL_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
NOT_IN_STRICT = ("oneOf", "allOf", "not", "patternProperties", "if", "dependentRequired")

TYPED = {"type", "enum", "const", "$ref", "anyOf"}  # one of these says what a value may be


def check_request(request: ModelRequest, model: Model) -> None:
    _check_tools(request)
    _check_output(request)
    _check_conversation(request)
    _check_capabilities(request, model)


def _check_tools(request: ModelRequest) -> None:
    if request.wire == "chat" and not request.tools:
        if request.raw.get("tools") is not None:
            raise bad_request("[] is too short - 'tools'", "tools")
        for name in ("tool_choice", "parallel_tool_calls"):
            if request.raw.get(name) is not None:
                raise bad_request(f"'{name}' is only allowed when 'tools' are specified.", name)
    seen: set[str] = set()
    for tool in request.tools:
        if not TOOL_NAME.fullmatch(tool.name):
            raise bad_request(
                f"Invalid tool name {tool.name!r}: expected letters, digits, '_' or '-', "
                "at most 64 characters.",
                "tools",
            )
        if tool.name in seen:
            raise bad_request(f"Tool names must be unique; {tool.name!r} is repeated.", "tools")
        seen.add(tool.name)
        _check_schema(tool.parameters, f"function '{tool.name}'", tool.strict)
    choice = request.tool_choice
    if choice.name and choice.name not in seen:
        raise bad_request(f"Tool choice {choice.name!r} not found in 'tools'.", "tool_choice")
    if choice.mode == "required" and not request.tools:
        raise bad_request("'tool_choice' is only allowed when 'tools' are given.", "tool_choice")


def _check_output(request: ModelRequest) -> None:
    output = request.output
    if output is None:
        return
    if output.kind == "json_schema":
        _check_schema(output.schema, f"response_format '{output.name}'", output.strict)
    elif not any("json" in message.text.lower() for message in request.messages):
        raise bad_request("'messages' must contain the word 'json' to use json_object output.")


def _check_schema(schema: Schema, owner: str, strict: bool) -> None:
    prefix = f"Invalid schema for {owner}"
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as error:
        raise bad_request(f"{prefix}: {error.message}") from error
    if broken := next(_broken_references(schema, schema), None):
        raise bad_request(f"{prefix}: {broken}.")
    if schema.get("type") != "object":
        raise bad_request(f"{prefix}: schema must have type 'object' at the root.")
    if strict:
        for path, problem in strict_problems(schema):
            raise bad_request(f"{prefix}: In context=({path}), {problem}")


def _broken_references(root: Schema, node: Any) -> Iterator[str]:
    if isinstance(node, list):
        for child in node:
            yield from _broken_references(root, child)
    if not isinstance(node, dict):
        return
    if isinstance(node.get("$ref"), str):
        seen, target = set(), node
        while isinstance(target, dict) and (reference := target.get("$ref")):
            if reference in seen:
                yield f"{reference!r} refers to itself"
                break
            seen.add(reference)
            try:
                target = follow(root, reference)
            except LookupError as error:
                yield str(error)
                break
    for child in node.values():
        yield from _broken_references(root, child)


def strict_problems(node: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """Where a schema leaves the subset that strict mode accepts."""
    if not isinstance(node, dict):
        return
    for keyword in NOT_IN_STRICT:
        if keyword in node:
            yield path, f"'{keyword}' is not permitted."
    if not TYPED.intersection(node):
        yield path, "schema must have a 'type' key."
    if "default" in node:
        yield path, "'default' is not permitted."
    if "$ref" in node and len(node) > 1 and path:
        extra = sorted(set(node) - {"$ref"})
        yield path, f"$ref cannot have keywords {extra}."
    if node.get("type") == "object" or "properties" in node:
        properties = node.get("properties", {})
        if node.get("additionalProperties") is not False:
            yield path, "'additionalProperties' is required to be supplied and to be false."
        missing = sorted(set(properties) - set(node.get("required", [])))
        if missing:
            yield path, f"'required' must include every key in properties. Missing {missing}."
    for group in ("properties", "$defs"):
        for name, child in node.get(group, {}).items():
            yield from strict_problems(child, f"{path}/{group}/{name}")
    if "items" in node:
        yield from strict_problems(node["items"], f"{path}/items")
    for index, child in enumerate(node.get("anyOf", [])):
        yield from strict_problems(child, f"{path}/anyOf/{index}")


def _check_conversation(request: ModelRequest) -> None:
    """Every tool call must be answered, and every tool message must answer a call."""
    open_calls: set[str] = set()
    for index, message in enumerate(request.messages):
        if message.role == "tool":
            if message.call_id not in open_calls:
                raise bad_request(
                    f"Message {index} is a tool result for {message.call_id!r}, which does not "
                    "answer a tool call in the preceding assistant message.",
                    "messages",
                )
            open_calls.discard(message.call_id)
            continue
        if open_calls:
            raise _unanswered(open_calls)
        ids = [call.id for call in message.tool_calls]
        if len(ids) != len(set(ids)):
            raise bad_request(f"Duplicate tool call ids in message {index}.", "messages")
        open_calls = set(ids)
    if open_calls:
        raise _unanswered(open_calls)


def _unanswered(call_ids: set[str]) -> GatewayError:
    return bad_request(
        "An assistant message with tool calls must be followed by a result for each call id. "
        f"Missing results for: {', '.join(sorted(call_ids))}.",
        "messages",
    )


def _check_capabilities(request: ModelRequest, model: Model) -> None:
    if request.wire not in model.wires:
        raise bad_request(f"{model.id} is not available on this endpoint.", "model")
    if any(message.images for message in request.messages) and not model.vision:
        raise GatewayError(
            404, "No endpoints found that support image input", error_type="not_found"
        )
    tokens = prompt_tokens(request)
    limit = model.context_tokens
    if limit and tokens + (request.max_output or 0) > limit:
        raise GatewayError(
            400,
            f"This endpoint's maximum context length is {limit} tokens. However, you requested "
            f"about {tokens + (request.max_output or 0)} tokens ({tokens} of input, "
            f"{request.max_output or 0} in the output).",
            error_type="context_length_exceeded",
            code="context_length_exceeded",
            param="messages",
        )
