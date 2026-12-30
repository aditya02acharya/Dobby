"""Messages between models: what is stored, and what each model may see again.

An assistant message is stored as the chat-completions message it was, plus our own notes under
`dobby`: which model wrote it, and the items of the Responses API if it came from there.
"""

import json
from collections.abc import Iterable
from typing import Any

from .json_schema import is_json_object

type Message = dict[str, Any]

OWN_KEY = "dobby"
# Opaque reasoning. Its author may refuse to go on without it, and nobody else can read it.
_PRIVATE = ("reasoning_details", "reasoning_content", "reasoning")


def sign(message: Message, author: str, items: list[dict[str, Any]] | None = None) -> Message:
    return {**message, OWN_KEY: {"author": author, **({"items": items} if items else {})}}


def items_for(message: Message, reader: str) -> list[dict[str, Any]] | None:
    """The Responses items of this message, if this same model wrote it there."""
    notes = message.get(OWN_KEY) or {}
    return notes.get("items") if notes.get("author") == reader else None


def for_reader(messages: Iterable[Message], reader: str) -> list[Message]:
    """The conversation as chat-completions messages that `reader` can be sent."""
    prepared = (_prepare(message, reader) for message in messages)
    return [message for message in prepared if message is not None]


def _prepare(message: Message, reader: str) -> Message | None:
    if message.get("role") != "assistant":
        return {key: value for key, value in message.items() if key != OWN_KEY}
    result: Message = {"role": "assistant", "content": message.get("content") or None}
    if calls := message.get("tool_calls"):
        result["tool_calls"] = [_with_valid_arguments(call) for call in calls]
    elif result["content"] is None:
        return None  # nothing was said, and several providers refuse an empty message
    author = (message.get(OWN_KEY) or {}).get("author")
    if author == reader:
        result |= {key: message[key] for key in _private_keys(message)}
    if items := items_for(message, reader):
        result[OWN_KEY] = {"author": reader, "items": items}  # the adapter takes this out
    return result


def _private_keys(message: Message) -> tuple[str, ...]:
    if "reasoning_details" in message:  # also when empty: one provider insists on its return
        return ("reasoning_details", "reasoning") if message.get("reasoning") else _PRIVATE[:1]
    return ("reasoning_content",) if "reasoning_content" in message else ()


def _with_valid_arguments(call: dict[str, Any]) -> dict[str, Any]:
    """Some providers parse the arguments again, and would refuse the broken ones of a mistake."""
    function = call["function"]
    arguments = function["arguments"]
    if not is_json_object(arguments):
        arguments = json.dumps({"invalid_arguments": arguments}) if arguments.strip() else "{}"
    named = {"name": function["name"], "arguments": arguments}
    return {"id": call["id"], "type": "function", "function": named}


def text_of(content: object) -> str:
    """The words in a content value, which may be a list of parts."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
