"""JSON schemas in the forms providers accept, and reading JSON that models wrote."""

import json
import re
from typing import Any

from pydantic import BaseModel

type Schema = dict[str, Any]

_DEEPEST = 60
_TOO_DEEP = "it is nested too deeply"
_FENCED = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL)

_NOT_STRICT = ("oneOf", "allOf", "not", "patternProperties", "if", "dependentRequired")
# Providers differ on these. They are left to our own check, which is the same for every model.
_LIMITS = (
    "default", "title", "examples", "format", "pattern", "minLength", "maxLength", "minimum",
    "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minItems", "maxItems",
    "uniqueItems", "minProperties", "maxProperties",
)  # fmt: skip


def loose_schema(model: type[BaseModel]) -> Schema:
    return model.model_json_schema()


def strict_schema(model: type[BaseModel]) -> Schema | None:
    """The schema for strict mode, or None when this model cannot be expressed in it.

    Strict mode wants every field required and nothing beside the named fields.
    """
    try:
        return _strict(model.model_json_schema())
    except _NotExpressible:
        return None


class _NotExpressible(Exception):
    pass


def _strict(node: Schema) -> Schema:
    if "$ref" in node:
        return {"$ref": node["$ref"]}  # nothing may stand beside it
    if any(keyword in node for keyword in _NOT_STRICT):
        raise _NotExpressible
    result = {key: value for key, value in node.items() if key not in _LIMITS}
    if node.get("type") == "object" or "properties" in node:
        properties = node.get("properties", {})
        if not properties or isinstance(node.get("additionalProperties"), dict):
            raise _NotExpressible  # a mapping with free keys
        result["properties"] = {name: _strict(child) for name, child in properties.items()}
        result["required"] = list(properties)
        result["additionalProperties"] = False
    elif not {"type", "enum", "const", "anyOf"}.intersection(node):
        raise _NotExpressible  # anything goes
    if "items" in node:
        result["items"] = _strict(node["items"])
    elif node.get("type") == "array":
        raise _NotExpressible
    if "anyOf" in node:
        result["anyOf"] = [_strict(child) for child in node["anyOf"]]
    if "$defs" in node:
        result["$defs"] = {name: _strict(child) for name, child in node["$defs"].items()}
    return result


def parameters_of(schema: Schema) -> Schema:
    """Arguments of a tool. Some connected servers leave out what every provider asks for."""
    return {"properties": {}, **schema, "type": "object"}


def read_json(text: str, *, strict: bool = False) -> Any:
    """What a model wrote, or ValueError with what is wrong with it.

    Line breaks inside strings pass unless `strict`. What could not be stored or sent on does not:
    numbers that JSON does not have, and nesting without end.
    """
    try:
        value = json.loads(text, strict=strict, parse_constant=_refuse_constant)
        _check_depth(value)
    except RecursionError:
        raise ValueError(_TOO_DEEP) from None
    return value


def is_json_object(text: str) -> bool:
    try:
        return isinstance(read_json(text, strict=True), dict)
    except ValueError:
        return False


def _refuse_constant(name: str) -> None:
    raise ValueError(f"{name} is not a number in JSON")


def _check_depth(value: object, levels: int = _DEEPEST) -> None:
    if levels == 0:
        raise ValueError(_TOO_DEEP)
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for child in value:
            _check_depth(child, levels - 1)


def find_json(text: str) -> str | None:
    """The JSON object in an answer that may have a fence or a few words around it."""
    if not text.lstrip().startswith("{") and (fenced := _FENCED.search(text)):
        text = fenced[1]
    start = text.find("{")
    if start < 0:
        return None
    try:
        value, _ = json.JSONDecoder(strict=False).raw_decode(text, start)
    except ValueError, RecursionError:
        end = text.rfind("}") + 1  # let the reader of the JSON say what is wrong with it
        return text[start:end] if end > start else text[start:]
    return json.dumps(value)  # without the line breaks in strings that a strict reader refuses
