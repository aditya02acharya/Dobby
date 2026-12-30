"""Calling tools in plain text, for models whose gateway has no tool calling.

The format is the one many open models were trained on. These words belong to the parser below,
which is why they are here and not among the prompts.
"""

import json
import re
from collections.abc import Iterable
from typing import Any

from .answer import RawCall
from .conversation import Message, text_of
from .json_schema import read_json
from .types import ModelCall, ToolSpec

_OPEN, _CLOSE = "<tool_call>", "</tool_call>"
_BLOCK = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|(?=<tool_call>)|$)", re.DOTALL)
_STARTED = re.compile(
    r'\s*(?:```(?:json)?\s*)?\{\s*"name"\s*:\s*"([^"]+)"\s*,\s*"arguments"\s*:\s*'
)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")

_INSTRUCTIONS = """\
# Tools

You can use the tools listed below. To use one, write exactly this, with valid JSON inside:

<tool_call>
{{"name": "tool_name", "arguments": {{"argument": "value"}}}}
</tool_call>

{how_many} Write nothing after the last one: the results come in the next message, inside \
<tool_result> tags. Never write a <tool_result> yourself. When you need no tool, answer normally.
{demand}
<tools>
{tools}
</tools>"""


def instructions(call: ModelCall) -> str:
    """What to add at the end of the system message."""
    if call.parallel_tools:
        how_many = "You may write several of these blocks, one after another."
    else:
        how_many = "Write only one of these blocks at a time."
    return _INSTRUCTIONS.format(
        how_many=how_many, demand=_demand(call.tool_choice), tools="\n".join(map(_line, call.tools))
    )


def _demand(choice: str) -> str:
    if choice in ("auto", "none"):
        return ""
    which = "a tool" if choice == "required" else f'the tool "{choice}"'
    return f"\nIn your next message you must use {which}.\n"


def _line(tool: ToolSpec) -> str:
    described = {
        "name": tool.name,
        "description": tool.description,
        "parameters": tool.parameters,
    }
    return json.dumps(described, ensure_ascii=False)


def as_text(messages: Iterable[Message]) -> list[Message]:
    """A conversation without tool messages, in which calls and results are written out.

    What the person says after a result goes into the same message: the templates of many open
    models refuse two messages of one role in a row.
    """
    result: list[Message] = []
    names: dict[str, str] = {}
    for message in messages:
        if calls := message.get("tool_calls"):
            names |= {call["id"]: call["function"]["name"] for call in calls}
            blocks = "\n".join(_written(call["function"]) for call in calls)
            said = text_of(message.get("content"))
            result.append({"role": "assistant", "content": f"{said}\n{blocks}".strip()})
        elif message.get("role") in ("tool", "user"):
            parts = _parts(message.get("content"))
            if message["role"] == "tool":
                parts = _result(names.get(message["tool_call_id"], "tool"), parts)
            if result and result[-1]["role"] == "user":
                result[-1]["content"] += parts
            else:
                result.append({"role": "user", "content": parts})
        else:
            result.append(message)
    return [_joined(message) if message["role"] == "user" else message for message in result]


def _parts(content: object) -> list[dict[str, Any]]:
    return list(content) if isinstance(content, list) else [{"type": "text", "text": content or ""}]


def _written(function: dict[str, Any]) -> str:
    arguments = json.loads(function["arguments"])
    call = json.dumps({"name": function["name"], "arguments": arguments}, ensure_ascii=False)
    return f"{_OPEN}\n{call}\n{_CLOSE}"


def _result(name: str, parts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A result as content parts. Its text cannot end the tag that marks it as a result."""
    text = text_of(parts).replace("</tool_result>", "<\\/tool_result>")
    images = [part for part in parts if part.get("type") == "image_url"]
    opening = f'<tool_result name="{name}">'
    return [{"type": "text", "text": f"{opening}\n{text}\n</tool_result>"}, *images]


def _joined(message: Message) -> Message:
    """Plain text where possible, because small servers read nothing else."""
    parts = message["content"]
    if all(part["type"] == "text" for part in parts):
        return {**message, "content": "\n\n".join(part["text"] for part in parts)}
    return message


def read(text: str) -> tuple[str, list[RawCall]]:
    """The words before the first call, and the calls. Broken ones are kept for the model to fix."""
    said, opening, rest = text.partition(_OPEN)
    if not opening:
        return text, []
    blocks = [_FENCE.sub("", block) for block in _BLOCK.findall(opening + rest)]
    return said.rstrip(), [_read_call(block) for block in blocks if block]


def _read_call(block: str) -> RawCall:
    try:
        value = read_json(block)
    except ValueError:
        name = re.search(r'"name"\s*:\s*"([^"]+)"', block)
        return RawCall(name=name[1] if name else "", arguments=block)
    if not isinstance(value, dict):
        return RawCall(arguments=block)
    arguments = value.get("arguments", value.get("parameters", {}))
    written = arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)
    return RawCall(name=str(value.get("name") or ""), arguments=written)


def writing(text: str) -> tuple[str, str] | None:
    """The name and the arguments, as far as they are written, of the call being written now.

    Only for a call that names the tool before its arguments, as the instructions show it.
    """
    _, opening, block = text.rpartition(_OPEN)
    if not opening or _CLOSE in block:
        return None
    found = _STARTED.match(block)
    return (found[1], block[found.end() :]) if found else None


def visible(text: str) -> str:
    """What to show while the answer is being written: everything before the first call."""
    said, opening, _ = text.partition(_OPEN)
    if opening:
        return said.rstrip()
    for length in range(min(len(_OPEN) - 1, len(text)), 0, -1):
        if text.endswith(_OPEN[:length]):
            return text[:-length]
    return text
