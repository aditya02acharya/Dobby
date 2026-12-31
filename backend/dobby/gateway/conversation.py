"""Messages between models: what is stored, and what each model may see again.

An assistant message is stored as the chat-completions message it was, plus our own notes under
`dobby`: which model wrote it, and its parts as the Responses or the Messages API gave them if it
came from there.
"""

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any

from .json_schema import is_json_object

type Message = dict[str, Any]

OWN_KEY = "dobby"
# Opaque reasoning. Its author may refuse to go on without it, and nobody else can read it.
PRIVATE = ("reasoning_details", "reasoning_content", "reasoning")
_COMMON_ID = re.compile(r"[A-Za-z0-9]{9}")

# Google refuses a tool call without the thought it came with. For a call that another model made,
# its documentation gives this in place of one.
_STAND_IN = {"google": {"thought_signature": "skip_thought_signature_validator"}}


def sign(
    message: Message,
    author: str,
    items: list[dict[str, Any]] | None = None,
    wire: str = "responses",
) -> Message:
    parts = {"items": items, "wire": wire} if items else {}
    return {**message, OWN_KEY: {"author": author, **parts}}


def without_thoughts(message: Message) -> Message:
    """An answer without its author's thinking, for where other words stand before it now. What a
    provider refuses a call without stays: Google's seal, and for others the field, if empty."""
    plain = {key: value for key, value in message.items() if key not in (*PRIVATE, OWN_KEY)}
    if author := (message.get(OWN_KEY) or {}).get("author"):
        plain[OWN_KEY] = {"author": author}
    if "reasoning_details" in message:
        details = message["reasoning_details"]
        plain["reasoning_details"] = [each for each in details if _is_sealed_by_google(each)]
    elif "reasoning_content" in message:
        plain["reasoning_content"] = ""
    return plain


def _is_sealed_by_google(detail: dict[str, Any]) -> bool:
    return str(detail.get("format") or "").startswith("google")


def kept_items(message: Message, wire: str) -> list[dict[str, Any]] | None:
    """Its parts as this API gave them, in a conversation prepared for their author."""
    notes = message.get(OWN_KEY) or {}
    return notes.get("items") if notes.get("wire", "responses") == wire else None


def for_reader(
    messages: Iterable[Message], reader: str, *, wants_signatures: bool = False
) -> list[Message]:
    """The conversation as chat-completions messages that `reader` can be sent."""
    ids: dict[str, str] = {}  # of the calls that others made
    prepared = (_prepare(message, reader, wants_signatures, ids) for message in messages)
    return [message for message in prepared if message is not None]


def _prepare(
    message: Message, reader: str, wants_signatures: bool, ids: dict[str, str]
) -> Message | None:
    if message.get("role") != "assistant":
        sent = {key: value for key, value in message.items() if key != OWN_KEY}
        if call_id := sent.get("tool_call_id"):
            sent["tool_call_id"] = ids.get(call_id, call_id)
        return sent
    result: Message = {"role": "assistant", "content": message.get("content") or None}
    notes = message.get(OWN_KEY) or {}
    own = notes.get("author") == reader
    if calls := message.get("tool_calls"):
        ids |= {call["id"]: call["id"] if own else _common_id(call["id"]) for call in calls}
        result["tool_calls"] = [
            _prepare_call(call, own=own) | {"id": ids[call["id"]]} for call in calls
        ]
        if wants_signatures and not own:
            result["tool_calls"][0]["extra_content"] = _STAND_IN  # the first one has it for all
    elif result["content"] is None:
        return None  # nothing was said, and several providers refuse an empty message
    if own:
        result |= {key: message[key] for key in _private_keys(message)}
        if notes.get("items"):
            result[OWN_KEY] = notes  # the adapter takes this out
    return result


def _private_keys(message: Message) -> tuple[str, ...]:
    if "reasoning_details" in message:  # also when empty: one provider insists on its return
        return ("reasoning_details", "reasoning") if message.get("reasoning") else PRIVATE[:1]
    return ("reasoning_content",) if "reasoning_content" in message else ()


def _prepare_call(call: dict[str, Any], *, own: bool) -> dict[str, Any]:
    """Some providers parse the arguments again, and would refuse the broken ones of a mistake."""
    function = call["function"]
    arguments = function["arguments"]
    if not is_json_object(arguments):
        arguments = json.dumps({"invalid_arguments": arguments}) if arguments.strip() else "{}"
    named = {"name": function["name"], "arguments": arguments}
    extra = {"extra_content": call["extra_content"]} if own and "extra_content" in call else {}
    return {"id": call["id"], "type": "function", "function": named, **extra}


def _common_id(call_id: str) -> str:
    """An id that every provider takes from another's conversation.

    Each has a rule for how they look. The strictest is Mistral's: nine letters and digits.
    """
    if _COMMON_ID.fullmatch(call_id):
        return call_id
    return hashlib.sha256(call_id.encode()).hexdigest()[:9]


def text_of(content: object) -> str:
    """The words in a content value, which may be a list of parts."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(str(part.get("text") or "") for part in content if isinstance(part, dict))
