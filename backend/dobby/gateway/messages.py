"""Anthropic's Messages API, in its own form.

Their OpenAI-compatible one is meant for trying models out: it has no prompt caching, ignores
strict schemas and does not return a model's thinking.
"""

import json
import re
from typing import Any

from .answer import Answer, RawCall, as_object, objects
from .chat import ANSWER_TOOL
from .conversation import Message, kept_items, text_of
from .json_schema import is_json_object, parameters_of
from .plan import Plan, Rung
from .preset import Preset
from .types import ModelCall, ToolSpec, Usage

PATH = "/messages"
_VERSION = "2026-10-21"
_BINDING = "thinking-binding-controls-2026-08-01"
_EPHEMERAL = {"type": "ephemeral"}  # kept for five minutes, and longer while it is used
_MARKABLE = ("text", "image", "tool_use", "tool_result")
_THOUGHTS = ("thinking", "redacted_thinking")
_DATA_URL = re.compile(r"data:(image/[\w.+-]+);base64,(.+)", re.DOTALL)
_EFFORTS = {"none": "low", "minimal": "low"}  # words of others
_MOST = 2**31

type Block = dict[str, Any]


def write_request(
    call: ModelCall, plan: Plan, preset: Preset, system: str, messages: list[Message]
) -> tuple[dict[str, Any], dict[str, str]]:
    """The body, and the headers it needs."""
    turns, moving = _turns(messages, plan)
    body: dict[str, Any] = {
        "model": call.model_ref.partition("/")[2],
        "max_tokens": plan.max_output,
        "messages": turns,
    }
    if system.strip():
        # Stands for the tools too, which come before it.
        body["system"] = [{"type": "text", "text": system, "cache_control": _EPHEMERAL}]
    _mark(turns, moving)
    body |= _tools(call, plan, preset)
    if plan.shape and plan.rung == Rung.STRICT:
        body["output_config"] = {"format": {"type": "json_schema", "schema": plan.shape.strict}}
    if plan.effort:
        effort = _EFFORTS.get(plan.effort, plan.effort)
        body["output_config"] = body.get("output_config", {}) | {"effort": effort}
    headers = {} if "anthropic-version" in dict(preset.headers) else {"anthropic-version": _VERSION}
    if thinking := _thinking(plan, body):
        body["thinking"] = thinking
        if "block_binding" in thinking:
            headers["anthropic-beta"] = _BINDING
    return body, headers


def _thinking(plan: Plan, body: dict[str, Any]) -> dict[str, Any] | None:
    if body.get("tool_choice", {}).get("type") in ("any", "tool"):
        return None  # a model cannot be made to call a tool and to think first
    earlier = any(
        block["type"] in _THOUGHTS for turn in body["messages"] for block in turn["content"]
    )
    if plan.thinking == "adaptive" or (plan.thinking is None and earlier):
        thinking: dict[str, Any] = {"type": "adaptive", "display": "summarized"}
        if earlier:
            # Newer models refuse earlier thinking when anything before it has changed since. Here
            # something always has: the state of the job, which is last and new at each step.
            # So the provider may leave out what does not fit any more.
            thinking["block_binding"] = {"prefix_mismatch_behavior": "drop_block"}
        return thinking
    return None


def _turns(messages: list[Message], plan: Plan) -> tuple[list[Block], int]:
    """The conversation, and how many blocks at its end will not be there the next time.

    That is the last thing said to the model, when it was not a tool result: in a job, how things
    stand now.
    """
    turns: list[Block] = []
    blocks: list[Block] = []
    for message in messages:
        blocks = _blocks(message, plan)
        if not blocks:
            continue
        role = "assistant" if message["role"] == "assistant" else "user"
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"] += blocks
        else:
            turns.append({"role": role, "content": blocks[:]})
    moves = bool(messages) and messages[-1]["role"] not in ("tool", "assistant")
    return turns, len(blocks) if moves else 0


def _blocks(message: Message, plan: Plan) -> list[Block]:
    content = message.get("content")
    if message["role"] == "tool":
        result = _parts(content) or [{"type": "text", "text": "(nothing)"}]
        return [{"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": result}]
    if message["role"] != "assistant":
        return _parts(content)
    if kept := kept_items(message, "messages"):
        wanted = kept if plan.return_thoughts else [b for b in kept if b["type"] not in _THOUGHTS]
        # As they came, except for empty text, which is given but not taken back.
        return [dict(b) for b in wanted if b["type"] != "text" or text_of(b.get("text")).strip()]
    calls = [
        {
            "type": "tool_use",
            "id": call["id"],
            "name": call["function"]["name"],
            "input": json.loads(call["function"]["arguments"]),
        }
        for call in message.get("tool_calls") or []
    ]
    return _parts(content) + calls


def _parts(content: object) -> list[Block]:
    parts = objects(content) if isinstance(content, list) else [{"text": content}]
    blocks = []
    for part in parts:
        if part.get("type") == "image_url":
            blocks.append({"type": "image", "source": _image(part["image_url"]["url"])})
        elif (text := part.get("text")) and text.strip():  # empty ones are refused
            blocks.append({"type": "text", "text": text})
    return blocks


def _image(url: str) -> Block:
    if match := _DATA_URL.fullmatch(url):
        return {"type": "base64", "media_type": match[1], "data": match[2]}
    return {"type": "url", "url": url}


def _mark(turns: list[Block], moving: int) -> None:
    """Say up to where the conversation will be the same the next time, so that it is kept.

    Two marks: at the end of what stays, and at the end of what stayed the last time, which is
    where the previous request left its mark. After many tool results the provider would not look
    back that far by itself.
    """
    if len(turns) == 1 and moving:
        return  # a single question
    last = len(turns) - 1
    before = max((i for i in range(last) if turns[i]["role"] == "user"), default=None)
    ends = [(last, len(turns[last]["content"]) - moving)] if turns else []
    if before is not None:
        ends.append((before, len(turns[before]["content"])))
    for index, end in ends:
        for block in reversed(turns[index]["content"][:end]):
            if block["type"] in _MARKABLE:
                block["cache_control"] = _EPHEMERAL
                break


def _tools(call: ModelCall, plan: Plan, preset: Preset) -> dict[str, Any]:
    if plan.rung == Rung.TOOL and plan.shape:
        tool = ToolSpec(ANSWER_TOOL, "Give your answer.", plan.shape.loose)
        return {
            "tools": [_tool(tool, preset)],
            "tool_choice": {"type": "tool", "name": ANSWER_TOOL},
        }
    if not call.tools or not plan.native_tools or plan.shape:
        return {}
    body: dict[str, Any] = {"tools": [_tool(tool, preset) for tool in call.tools]}
    choice: dict[str, Any] = {"type": "auto"}
    if call.tool_choice == "none":
        choice = {"type": "none"}
    elif call.tool_choice != "auto" and plan.force_tools:
        choice = {"type": "tool", "name": call.tool_choice}
        if call.tool_choice == "required":
            choice = {"type": "any"}
    if not call.parallel_tools and plan.parallel_field and choice["type"] != "none":
        choice["disable_parallel_tool_use"] = True
    if choice != {"type": "auto"}:
        body["tool_choice"] = choice
    return body


def _tool(tool: ToolSpec, preset: Preset) -> Block:
    described = {
        "name": tool.name,
        "description": tool.description,
        "input_schema": parameters_of(tool.parameters),
    }
    if preset.streams_arguments:
        # Otherwise long arguments, such as a whole document, arrive in one burst at the end.
        # What arrives is then not checked there, and is checked here like that of any model.
        described["eager_input_streaming"] = True
    return described


class MessagesReader:
    """Follows the stream of events, in which the answer grows block by block."""

    def __init__(self) -> None:
        self.answer = Answer()
        self.writing: RawCall | None = None  # the call that arrived last, finished or not
        self._blocks: dict[int, Block] = {}
        self._arguments: dict[int, RawCall] = {}
        self._used: dict[str, Any] = {}

    def feed(self, event: dict[str, Any]) -> None:
        index = event.get("index")
        at = index if isinstance(index, int) else -1
        match event.get("type"):
            case "message_start":
                self._read_message(as_object(event.get("message")))
            case "message":  # a gateway may not stream at all
                self._read_message(event)
            case "content_block_start":
                self._start(at, as_object(event.get("content_block")))
            case "content_block_delta" if at in self._blocks:
                self._grow(at, as_object(event.get("delta")))
            case "message_delta":
                self._read_end(as_object(event.get("delta")))
                self._read_usage(event.get("usage"), final=True)
            case "message_stop":
                self.answer.reached_end = True
            case "error":
                self.answer.error = as_object(event.get("error")) or event

    def close(self) -> Answer:
        answer = self.answer
        discarded = answer.finish in ("refusal", "schema_enforcement_failed")
        if not discarded:  # such an answer may be cut in the middle of a call
            answer.calls = [self._arguments[at] for at in sorted(self._arguments)]
        blocks = [self._blocks[at] for at in sorted(self._blocks)]
        answer.reasoning = "\n".join(
            filter(None, (text_of(block.get("thinking")) for block in blocks))
        )
        if answer.finish is not None and not discarded:
            answer.items = [self._whole(at) for at in sorted(self._blocks)]
        return answer

    def _start(self, at: int, block: Block) -> None:
        kind = block.get("type")
        if not isinstance(kind, str):
            return
        self._blocks[at] = dict(block)
        if kind == "tool_use":
            given = block.get("input")
            self.writing = self._arguments[at] = RawCall(
                id=str(block.get("id") or ""),
                name=str(block.get("name") or ""),
                arguments=json.dumps(given, ensure_ascii=False) if given else "",
            )
        elif kind == "text":
            self._blocks[at]["text"] = text_of(block.get("text"))
            self.answer.text += self._blocks[at]["text"]

    def _grow(self, at: int, delta: Block) -> None:
        block = self._blocks[at]
        match delta.get("type"):
            case "text_delta":
                text = text_of(delta.get("text"))
                block["text"] = text_of(block.get("text")) + text
                self.answer.text += text
            case "input_json_delta" if at in self._arguments:
                self._arguments[at].arguments += text_of(delta.get("partial_json"))
            case "thinking_delta":
                block["thinking"] = text_of(block.get("thinking")) + text_of(delta.get("thinking"))
            case "signature_delta":
                signature = text_of(delta.get("signature"))
                block["signature"] = text_of(block.get("signature")) + signature

    def _whole(self, at: int) -> Block:
        block = self._blocks[at]
        if at not in self._arguments:
            return block
        arguments = self._arguments[at].arguments
        given = json.loads(arguments) if is_json_object(arguments) else {}
        return {**block, "input": given}

    def _read_message(self, message: Block) -> None:
        answer = self.answer
        answer.model = str(message.get("model") or "") or answer.model
        answer.generation_id = str(message.get("id") or "") or answer.generation_id
        for at, block in enumerate(objects(message.get("content"))):
            self._start(at, block)
        self._read_end(message)
        self._read_usage(message.get("usage"), final=answer.finish is not None)

    def _read_end(self, said: Block) -> None:
        if not isinstance(reason := said.get("stop_reason"), str):
            return
        self.answer.finish = reason.lower()
        if reason == "refusal":
            details = as_object(said.get("stop_details"))
            why = text_of(details.get("explanation")) or text_of(details.get("category"))
            self.answer.refusal = why or "The model declined to answer."

    def _read_usage(self, usage: object, *, final: bool) -> None:
        """The counts at the start hold no answer yet, so alone they are not a report."""
        self._used |= {name: value for name, value in as_object(usage).items() if value is not None}
        if not final or not {"input_tokens", "output_tokens"} & self._used.keys():
            return
        read = _count(self._used, "cache_read_input_tokens")
        written = _count(self._used, "cache_creation_input_tokens")
        details = as_object(self._used.get("output_tokens_details"))
        self.answer.usage = Usage(
            input_tokens=_count(self._used, "input_tokens") + read + written,
            cached_tokens=read,
            cache_write_tokens=written,
            output_tokens=_count(self._used, "output_tokens"),
            reasoning_tokens=_count(details, "thinking_tokens"),
            reported=True,
        )


def _count(counts: dict[str, Any], name: str) -> int:
    value = counts.get(name)
    return value if type(value) is int and 0 <= value < _MOST else 0
