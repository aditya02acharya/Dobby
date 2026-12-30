"""Reading request bodies: what both APIs have in common.

A field of the wrong type gets the 400 a provider gives, never a crash.
"""

from typing import Any

from .errors import bad_request
from .request import OutputFormat, Tool, ToolChoice

JSON_TYPES: dict[type, str] = {
    str: "a string",
    int: "an integer",
    dict: "an object",
    list: "an array",
}


def field[T](body: dict[str, Any], name: str, kind: type[T], where: str = "") -> T | None:
    """An optional field. Missing and null are the same."""
    value = body.get(name)
    if value is None:
        return None
    if type(value) is not kind:  # exact, because True is an int in Python
        raise bad_request(f"Invalid type for '{where}{name}': expected {JSON_TYPES[kind]}.", name)
    return value


def objects(body: dict[str, Any], name: str, where: str = "") -> list[dict[str, Any]]:
    """An optional array of objects."""
    items = field(body, name, list, where) or []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise bad_request(
                f"Invalid type for '{where}{name}[{index}]': expected an object.", name
            )
    return items


def read_limit(body: dict[str, Any], *names: str) -> int | None:
    """The output limit, under the first of these names that is present."""
    for name in names:
        limit = field(body, name, int)
        if limit is not None:
            if limit < 1:
                raise bad_request(f"Invalid '{name}': expected at least 1, got {limit}.", name)
            return limit
    return None


def read_tool(described: dict[str, Any]) -> Tool:
    parameters = field(described, "parameters", dict, "tools.")
    return Tool(
        name=field(described, "name", str, "tools.") or "",
        description=field(described, "description", str, "tools.") or "",
        parameters=parameters or {"type": "object", "properties": {}},
        # When omitted, the Responses API adapts the schema quietly instead of rejecting it.
        strict=described.get("strict") is True,
    )


def read_tool_choice(choice: Any, *, nested: bool) -> ToolChoice:
    """`nested` is the chat form, where the name sits inside "function"."""
    if choice is None:
        return ToolChoice()
    if choice in ("auto", "none", "required"):
        return ToolChoice(mode=choice)
    if isinstance(choice, dict) and choice.get("type") == "function":
        named = field(choice, "function", dict, "tool_choice.") or {} if nested else choice
        if name := field(named, "name", str, "tool_choice."):
            return ToolChoice(mode="required", name=name)
    raise bad_request(f"Invalid value for 'tool_choice': {choice!r}.", "tool_choice")


def read_output(value: dict[str, Any] | None, where: str, *, nested: bool) -> OutputFormat | None:
    """`nested` is the chat form, where the schema sits inside "json_schema"."""
    kind = value.get("type") if value else None
    if value is None or kind == "text":
        return None
    if kind == "json_object":
        return OutputFormat("json_object")
    described = field(value, "json_schema", dict, f"{where}.") or {} if nested else value
    name = field(described, "name", str, f"{where}.")
    if kind != "json_schema" or not name:
        raise bad_request(f"'{where}' needs a type and, for json_schema, a named schema.", where)
    return OutputFormat(
        "json_schema",
        name=name,
        schema=field(described, "schema", dict, f"{where}.") or {},
        strict=described.get("strict") is True,
    )


def join_content(content: Any, where: str) -> tuple[str, int]:
    """Text and number of images in a content value of either API."""
    if content is None:
        return "", 0
    if isinstance(content, str):
        return content, 0
    if not isinstance(content, list):
        raise bad_request(f"Invalid type for '{where}': expected a string or an array.", where)
    texts, images = [], 0
    for part in content:
        kind = part.get("type") if isinstance(part, dict) else None
        if kind in ("text", "input_text", "output_text"):
            texts.append(field(part, "text", str, f"{where}.") or "")
        elif kind in ("image_url", "input_image"):
            images += 1
        elif kind == "refusal":
            texts.append(field(part, "refusal", str, f"{where}.") or "")
        else:
            raise bad_request(f"Unsupported content part {kind!r} in '{where}'.", where)
    return "\n".join(texts), images
