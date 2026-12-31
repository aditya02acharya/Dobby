"""Prints the contract's models as an OpenAPI document, for `generate.ts`.

The API's own document covers only the routes that exist, and FastAPI names a model `Limits`,
`Limits-Input` or `Limits-Output` depending on which routes use it. Reading the contract directly
gives every type one lasting name: `Limits` is what the API returns, with every field present, and
`LimitsInput` is what may be sent, where fields with a default can be left out.
"""

import json
import sys
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import JsonSchemaMode, models_json_schema

from dobby import contract
from dobby.contract import Contract

type Schema = dict[str, Any]

PREFIX = "#/components/schemas/"
REQUEST_SUFFIXES = (
    "Create", "Edit", "Write", "Revert", "Activate",
    "QuestionAnswer", "AskAnswer", "ActionDecision", "CheckWaiver", "SignIn",
    "MaterialIn", "MaterialChange",
)  # fmt: skip
SENT_WHOLE = {"Settings"}  # both read and written under the same name


def is_request(name: str) -> bool:
    return name.endswith(REQUEST_SUFFIXES)


def schemas(models: list[type[BaseModel]], mode: JsonSchemaMode) -> dict[str, Schema]:
    _, document = models_json_schema([(m, mode) for m in models], ref_template=PREFIX + "{model}")
    return {name: without_titles(body) for name, body in document["$defs"].items()}


def without_titles(node: Any) -> Any:
    """Pydantic's titles only repeat the field's name."""
    if isinstance(node, dict):
        return {k: without_titles(v) for k, v in node.items() if k != "title" or isinstance(v, dict)}
    if isinstance(node, list):
        return [without_titles(value) for value in node]
    return node


def references(node: Any) -> set[str]:
    if isinstance(node, dict):
        ref = node.get("$ref")
        found = {ref.removeprefix(PREFIX)} if isinstance(ref, str) else set()
        return found.union(*(references(value) for value in node.values()))
    if isinstance(node, list):
        return set().union(*(references(value) for value in node))
    return set()


def renamed(node: Any, names: set[str]) -> Any:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.removeprefix(PREFIX) in names:
            return {**node, "$ref": f"{ref}Input"}
        return {key: renamed(value, names) for key, value in node.items()}
    if isinstance(node, list):
        return [renamed(value, names) for value in node]
    return node


def nested_inputs(accepted: dict[str, Schema]) -> set[str]:
    """Models that are sent as part of a request but are also returned."""
    waiting = {name for name in accepted if is_request(name)} | SENT_WHOLE
    seen: set[str] = set()
    while waiting:
        name = waiting.pop()
        seen.add(name)
        waiting |= {ref for ref in references(accepted[name]) if ref not in seen}
    return {name for name in seen if not is_request(name) and "properties" in accepted[name]}


def main() -> None:
    models = [
        value
        for value in vars(contract).values()
        if isinstance(value, type) and issubclass(value, Contract) and value is not Contract
    ]
    returned = schemas(models, "serialization")
    accepted = schemas(models, "validation")
    inputs = nested_inputs(accepted)
    result: dict[str, Schema] = {}
    for name, body in returned.items():
        if is_request(name):
            result[name] = renamed(accepted[name], inputs)
            continue
        # The API always sends every field, whether or not it has a default.
        result[name] = {**body, "required": list(body["properties"])} if "properties" in body else body
        if name in inputs:
            result[f"{name}Input"] = renamed(accepted[name], inputs)
    json.dump(
        {
            "openapi": "3.1.0",
            "info": {"title": "Dobby contract", "version": "1"},
            "paths": {},
            "components": {"schemas": dict(sorted(result.items()))},
        },
        sys.stdout,
        indent=2,
    )


if __name__ == "__main__":
    main()
