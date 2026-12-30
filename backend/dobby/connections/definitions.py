"""What a server says about a tool, and what a person therefore has to agree to."""

import re
from dataclasses import dataclass
from typing import Any

from mcp.types import Tool as ListedTool

from dobby.contract import ActionChange, Verb
from dobby.core.canonical import canonical_json, fingerprint
from dobby.core.characters import show_hidden

_NAME = re.compile(r"[A-Za-z0-9_./-]{1,128}")
_LONGEST_DESCRIPTION = 10_000
_LARGEST_SCHEMA = 50_000

# In place of a definition's hash once the server no longer lists a tool that people had accepted.
# The record stays, so that they are told instead of finding the tool quietly missing.
GONE = "gone"

# From least to most authority. Only a person may move a tool towards the start.
_AUTHORITY = [Verb.INSPECT, Verb.DRAFT, Verb.CHANGE, Verb.SHARE, Verb.PUBLISH, Verb.SPEND]


class Unreviewable(Exception):
    """Nobody could judge this definition, so the tool is left out."""


@dataclass(frozen=True)
class Definition:
    """All of a tool that the agent or a person ever sees. Its hash is what a person accepts."""

    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any]

    @property
    def hash(self) -> str:
        return fingerprint({"name": self.name, **self.content()})

    def content(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "input_schema": self.input_schema,
            "annotations": self.annotations,
        }

    @property
    def usual_verb(self) -> Verb:
        """A suggestion from the server's own claims. It counts once a person accepts the tool."""
        if self.annotations.get("readOnlyHint") is True:
            return Verb.INSPECT
        return Verb.SHARE if self.annotations.get("openWorldHint") is True else Verb.CHANGE

    @property
    def claims(self) -> str:
        """The server's annotations in words, for the person who decides."""
        said = self.annotations
        if said.get("readOnlyHint") is True:
            return "The server says this only reads."
        if not said:
            return "The server does not say what this changes."
        parts = ["changes things"]
        if said.get("destructiveHint", True):
            parts.append("may delete or overwrite")
        if said.get("openWorldHint", True):
            parts.append("may reach people or systems elsewhere")
        return f"The server says this {', '.join(parts)}."


def read_definition(tool: ListedTool) -> Definition:
    """Hidden characters are written out, so that a person reads what the agent will read."""
    if not _NAME.fullmatch(tool.name):
        raise Unreviewable(f"{show_hidden(tool.name)[:80]!r} is not a usable name")
    description = show_hidden(tool.description or "")
    if len(description) > _LONGEST_DESCRIPTION:
        raise Unreviewable(f"the description of {tool.name} is too long to review")
    try:
        schema = _visible(tool.input_schema)
        size = len(canonical_json(schema))
    except (ValueError, RecursionError) as error:  # NaN is no JSON, though many write it
        raise Unreviewable(f"the arguments of {tool.name} cannot be read") from error
    if size > _LARGEST_SCHEMA:
        raise Unreviewable(f"the arguments of {tool.name} are too long to review")
    annotations = tool.annotations
    return Definition(
        name=tool.name,
        description=description,
        input_schema=schema,
        annotations=_visible(annotations.model_dump(mode="json", by_alias=True, exclude_none=True))
        if annotations
        else {},
    )


def _visible(value: Any) -> Any:
    match value:
        case str():
            return show_hidden(value)
        case dict():
            return {show_hidden(str(key)): _visible(item) for key, item in value.items()}
        case list():
            return [_visible(item) for item in value]
    return value


def more_authority(one: Verb, other: Verb) -> Verb:
    return max(one, other, key=_AUTHORITY.index)


def definition_changes(before: dict[str, Any], after: dict[str, Any]) -> list[ActionChange]:
    """The parts of a definition that differ, as text a person can compare."""
    return [
        ActionChange(field=field, before=_as_text(before.get(field)), after=_as_text(value))
        for field, value in after.items()
        if before.get(field) != value
    ]


def _as_text(value: Any) -> str:
    return value if isinstance(value, str) else canonical_json(value).decode()
