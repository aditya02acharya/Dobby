"""Tool schemas in their shortest form: small models read them better, and all of them are cheaper.

What is left out is still enforced, because the arguments are validated against the full schema.
"""

import json
from typing import Any

type Schema = dict[str, Any]

_LEFT_OUT = frozenset({"title", "$defs", "minLength", "maxLength", "$schema"})
_NO_DEFAULT: tuple[Any, ...] = (None, "", [], {})
_LISTS_OF_SCHEMAS = ("anyOf", "oneOf", "allOf")
_DEFINITION = "#/$defs/"


class _Recursive(Exception):
    pass


def short_schema(schema: Schema) -> Schema:
    """The same arguments, without titles, empty defaults and references to other places."""
    try:
        short = _short(schema, schema.get("$defs", {}), ())
    except _Recursive:
        return schema
    # A schema of another system may refer to a definition from a place that is not read here.
    return schema if '"$ref"' in json.dumps(short) else short


def _short(node: Any, definitions: Schema, inside: tuple[str, ...]) -> Any:
    if not isinstance(node, dict):
        return node  # `true` is a schema too
    if (reference := node.get("$ref")) is not None:
        name = str(reference).removeprefix(_DEFINITION)
        if name in inside or name not in definitions:
            raise _Recursive
        node = definitions[name] | {key: value for key, value in node.items() if key != "$ref"}
        inside = (*inside, name)
    short: Schema = {}
    for key, value in node.items():
        if key in _LEFT_OUT or (key == "default" and value in _NO_DEFAULT):
            continue
        if key == "properties":
            short[key] = {name: _short(child, definitions, inside) for name, child in value.items()}
        elif key in _LISTS_OF_SCHEMAS:
            short[key] = [_short(child, definitions, inside) for child in value]
        elif key in ("items", "additionalProperties"):
            short[key] = _short(value, definitions, inside)
        else:
            short[key] = value
    return _without_null(short)


def _without_null(node: Schema) -> Schema:
    """An argument that may be null may also be left out, which says the same in fewer words."""
    options = [each for each in node.get("anyOf", []) if each != {"type": "null"}]
    if len(options) != 1:
        return node
    return options[0] | {key: value for key, value in node.items() if key != "anyOf"}
