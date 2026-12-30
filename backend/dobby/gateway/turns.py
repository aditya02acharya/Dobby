"""Making a turn of an answer: tool calls that can be run, and an honest reason for the end."""

import json
from dataclasses import replace
from typing import Any

from dobby.core.ids import new_id

from . import tool_text
from .answer import Answer, RawCall
from .conversation import sign
from .json_schema import is_json_object, read_json
from .plan import Plan
from .types import Finish, ModelCall, ModelTurn, ToolCall

_FINISHES = {
    "length": Finish.LENGTH,
    "schema_enforcement_failed": Finish.LENGTH,  # Anthropic's own name for it in the chat format
    "max_tokens": Finish.LENGTH,
    "max_output_tokens": Finish.LENGTH,
    "model_length": Finish.LENGTH,
    "model_context_window_exceeded": Finish.LENGTH,
    "content_filter": Finish.CONTENT_FILTER,
    "safety": Finish.CONTENT_FILTER,
    "recitation": Finish.CONTENT_FILTER,
    "prohibited_content": Finish.CONTENT_FILTER,
    "sensitive": Finish.CONTENT_FILTER,
    "refusal": Finish.REFUSAL,
}
_THINK, _THOUGHT = "<think>", "</think>"
_ID_LENGTH = 9  # one maker takes no other, and nobody minds


def visible(text: str, plan: Plan) -> str:
    """The part of an unfinished answer that is meant for people."""
    if _THINK.startswith(text.strip()):
        return ""  # it may be about to think
    said, _ = _split_thinking(text)
    return said if plan.native_tools else tool_text.visible(said)


def call_in_text(text: str, plan: Plan) -> tuple[str, str] | None:
    """The tool call an unfinished answer is writing into its text: its name and its arguments so
    far. None for a model that calls tools the usual way, whose reader knows."""
    return None if plan.native_tools else tool_text.writing(text)


def make_turn(answer: Answer, call: ModelCall, plan: Plan, notes: tuple[str, ...]) -> ModelTurn:
    text, thinking = _split_thinking(answer.text)
    calls = answer.calls
    if call.tools and not plan.native_tools and plan.shape is None:
        text, calls = tool_text.read(text)
    given_ids = [call.id for call in calls]
    calls = _with_ids(calls)
    keeps_ids = given_ids == [call.id for call in calls]
    finish = _FINISHES.get(answer.finish or "", Finish.STOP)
    cut = finish == Finish.LENGTH
    if calls:
        # Whatever reason the gateway gives. Some say "stop" here, and "length" shows in the call.
        finish = Finish.TOOL_CALLS
    elif answer.refusal:
        text, finish = text or answer.refusal, Finish.REFUSAL
    offered = [tool.name for tool in call.tools]
    return ModelTurn(
        text=text,
        tool_calls=[_read_call(raw, offered, cut=cut and raw is calls[-1]) for raw in calls],
        raw=_message(
            answer if keeps_ids else replace(answer, items=[]),
            call.model_ref,
            text,
            calls,
            plan.wire,
        ),
        finish=finish,
        usage=answer.usage,
        model=answer.model or call.model_ref.partition("/")[2],
        provider=answer.provider,
        reasoning=answer.reasoning or thinking,
        notes=notes,
    )


def _split_thinking(text: str) -> tuple[str, str]:
    """Some servers leave the model's thinking in the text, between tags at the start.

    The first tag is missing when the server's template writes it for the model.
    """
    if not text.lstrip().startswith(_THINK) and f"\n{_THOUGHT}\n" not in f"\n{text}":
        return text, ""
    thinking, _, said = text.lstrip().removeprefix(_THINK).partition(_THOUGHT)
    return said.lstrip(), thinking.strip()


def _with_ids(calls: list[RawCall]) -> list[RawCall]:
    """Each call needs an id that no other in the conversation has, to match its result."""
    used: set[str] = set()
    for call in calls:
        if not call.id or call.id in used:
            call.id = new_id("call")[-_ID_LENGTH:]
        used.add(call.id)
    return calls


def _read_call(raw: RawCall, offered: list[str], *, cut: bool) -> ToolCall:
    arguments, error = _read_arguments(raw.arguments)
    if offered and raw.name not in offered:
        name = f'no tool named "{raw.name}"' if raw.name else "no tool name in this call"
        error = f"There is {name}. The tools are: {', '.join(offered)}."
    elif error and cut:
        error = "The call was cut off at the output limit. Send it again with less text in it."
    return ToolCall(raw.id, raw.name, arguments, error)


def _read_arguments(written: str) -> tuple[dict[str, Any], str | None]:
    if not written.strip():
        return {}, None
    try:
        value = read_json(written)
        if isinstance(value, str):  # encoded twice
            value = read_json(value)
    except ValueError as problem:
        return {}, f"The arguments are not valid JSON ({problem}). Send the whole call again."
    if not isinstance(value, dict):
        return {}, "The arguments must be a JSON object. Send the whole call again."
    return value, None


def _message(
    answer: Answer, author: str, text: str, calls: list[RawCall], wire: str
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": text or None}
    if calls:
        message["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name or "unnamed", "arguments": _repeatable(call)},
                **({"extra_content": call.extra} if call.extra else {}),
            }
            for call in calls
        ]
    # A call without arguments may come with none at all.
    returnable = all(not c.arguments.strip() or is_json_object(c.arguments) for c in calls)
    return sign(message | answer.message, author, answer.items if returnable else None, wire)


def _repeatable(call: RawCall) -> str:
    """The arguments as every provider reads them. What we could not read stays as it was."""
    if is_json_object(call.arguments):
        return call.arguments
    arguments, error = _read_arguments(call.arguments)
    return call.arguments if error else json.dumps(arguments, ensure_ascii=False)
