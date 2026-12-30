"""Build a valid value for a JSON schema from a few known fields.

Scenarios state what matters ("title", "query"); everything else the schema requires is filled with
a neutral value. A field that has since been renamed or retyped falls back to neutral instead of
breaking the scenario.
"""

import math
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from .request import Schema

FORMATS = {
    "date": "2026-12-30",
    "date-time": "2026-12-30T09:00:00Z",
    "time": "09:00:00Z",
    "email": "someone@example.com",
    "uri": "https://example.com/",
    "uuid": "00000000-0000-4000-8000-000000000000",
}
UNSET = object()


def fill(schema: Schema, known: Any = UNSET, *, yes: bool = False) -> Any:
    """A valid instance. `yes` answers unknown booleans with True.

    Raises ValueError for constraints it cannot meet by itself, such as a pattern.
    """
    value = _Filler(schema, yes).value(schema, known)
    problem = best_match(Draft202012Validator(schema).iter_errors(value))
    if problem:
        raise ValueError(f"Cannot fill {problem.json_path}: {problem.message}")
    return value


def follow(root: Schema, reference: str) -> Schema:
    """The schema a local reference such as "#/$defs/Clause" points to."""
    if not reference.startswith("#"):
        raise LookupError(f"{reference!r} is not a local reference")
    target: Any = root
    for step in reference.split("/")[1:]:
        name = step.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or name not in target:
            raise LookupError(f"{reference!r} points to nothing")
        target = target[name]
    return target


class _Filler:
    def __init__(self, root: Schema, yes: bool) -> None:
        self.root = root
        self.validator = Draft202012Validator(root)  # resolves references against the root
        self.yes = yes

    def value(self, schema: Any, known: Any) -> Any:
        if not isinstance(schema, dict):
            return None if known is UNSET else known
        schema = self._resolve(schema)
        if "anyOf" in schema or "oneOf" in schema:
            return self._choose(schema.get("anyOf") or schema["oneOf"], known)
        kind = schema.get("type")
        if isinstance(kind, list):
            return self._choose([{**schema, "type": each} for each in kind], known)
        if kind == "object" or "properties" in schema:
            return self._object(schema, known)
        if kind == "array" and (known is UNSET or isinstance(known, list)):
            return self._array(schema, known)
        if known is not UNSET and self._valid(schema, known):
            return known
        return self._neutral(schema)

    def _resolve(self, schema: Schema) -> Schema:
        while "$ref" in schema:
            beside = {key: value for key, value in schema.items() if key != "$ref"}
            schema = {**follow(self.root, schema["$ref"]), **beside}
        for part in schema.get("allOf", []):
            schema = {**self._resolve(part), **schema}
        return schema

    def _choose(self, options: list[Schema], known: Any) -> Any:
        if known is not UNSET:
            for option in options:
                if self._valid(option, known):
                    return known
            for option in options:  # objects and lists may only need completing
                if self._same_shape(option, known):
                    return self.value(option, known)
        if any(self._resolve(option).get("type") == "null" for option in options):
            return None
        return self.value(options[0], UNSET)

    def _same_shape(self, option: Schema, known: Any) -> bool:
        kind = self._resolve(option).get("type")
        return (kind == "object" and isinstance(known, dict)) or (
            kind == "array" and isinstance(known, list)
        )

    def _object(self, schema: Schema, known: Any) -> dict[str, Any]:
        given = known if isinstance(known, dict) else {}
        properties = schema.get("properties", {})
        required = set(schema.get("required", []))
        result = {
            name: self.value(child, given.get(name, UNSET))
            for name, child in properties.items()
            if name in required or name in given
        }
        if schema.get("additionalProperties", True) is not False:
            result |= {name: value for name, value in given.items() if name not in properties}
        return result

    def _array(self, schema: Schema, known: Any) -> list[Any]:
        items = [] if known is UNSET else list(known)
        items += [UNSET] * (schema.get("minItems", 0) - len(items))
        return [self.value(schema.get("items", {}), item) for item in items]

    def _valid(self, schema: Schema, value: Any) -> bool:
        return self.validator.evolve(schema=schema).is_valid(value)

    def _neutral(self, schema: Schema) -> Any:
        candidates = [
            *([schema["const"]] if "const" in schema else schema.get("enum", [])),
            schema.get("default"),
            *schema.get("examples", []),
        ]
        match schema.get("type"):
            case "string":
                candidates.append(_neutral_text(schema))
            case "integer" | "number":
                candidates += _neutral_numbers(schema)
            case "boolean":
                candidates.append(self.yes)
            case "array":
                candidates.append(self._array(schema, UNSET))
        fitting = (candidate for candidate in candidates if self._valid(schema, candidate))
        return next(fitting, None)  # when nothing fits, `fill` reports where


def _neutral_text(schema: Schema) -> str:
    text = FORMATS.get(schema.get("format", ""), "Mock text")
    text = text.ljust(schema.get("minLength", 0), ".")
    return text[: schema.get("maxLength", len(text))]


def _neutral_numbers(schema: Schema) -> list[int | float]:
    """Likely values, simplest first. Not every one satisfies the schema."""
    low = schema.get("minimum", schema.get("exclusiveMinimum"))
    high = schema.get("maximum", schema.get("exclusiveMaximum"))
    numbers: list[int | float] = [1, 0]
    if low is not None:
        numbers += [low, math.floor(low) + 1]
    if high is not None:
        numbers += [high, math.ceil(high) - 1]
    if low is not None and high is not None:
        numbers.append((low + high) / 2)
    if step := schema.get("multipleOf"):
        numbers += [step, math.ceil((low or 0) / step) * step, (low or 0) // step * step + step]
    return numbers
