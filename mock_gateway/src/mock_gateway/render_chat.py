"""Write an exchange as /v1/chat/completions, whole or as a stream."""

import json
from collections.abc import Iterator
from typing import Any

from .errors import GatewayError
from .exchange import Exchange, pieces
from .request import ToolCall

PROVIDER = "Mock"
TEXT_PIECE = 24
ARGUMENT_PIECE = 12
DONE = "data: [DONE]\n\n"
BROKEN = GatewayError(
    502, "The provider disconnected.", error_type="provider_unavailable", code=502
)


def chat_body(exchange: Exchange) -> dict[str, Any]:
    reply = exchange.reply
    message: dict[str, Any] = {"role": "assistant", "content": reply.text or None}
    if reply.calls:
        message["tool_calls"] = [
            {"index": index, **_call(call, call.arguments)}
            for index, call in enumerate(reply.calls)
        ]
    message |= _reasoning(exchange)
    choice: dict[str, Any] = {"index": 0, "message": message, "finish_reason": reply.finish}
    match reply.delivery.ending:
        case "silent":
            choice["finish_reason"] = None
        case "error":
            choice |= {"finish_reason": "error", "error": BROKEN.detail()}
    body = {**_envelope(exchange, "chat.completion"), "choices": [choice]}
    return body | ({"usage": chat_usage(exchange)} if reply.delivery.report_usage else {})


def chat_stream(exchange: Exchange) -> Iterator[str]:
    reply = exchange.reply
    envelope = _envelope(exchange, "chat.completion.chunk")

    def chunk(delta: dict[str, Any], finish: str | None = None) -> str:
        choice = {"index": 0, "delta": delta, "finish_reason": finish}
        return _data({**envelope, "choices": [choice]})

    yield chunk({"role": "assistant", "content": ""})
    if thinking := _reasoning(exchange):
        yield chunk(thinking)
    for text in pieces(reply.text, TEXT_PIECE):
        yield chunk({"content": text})
    for fragment in _call_fragments(exchange):
        yield chunk({"tool_calls": [fragment]})
    match reply.delivery.ending:
        case "silent":
            return
        case "error":
            yield chat_stream_error(BROKEN, envelope)
            return
    yield chunk({}, reply.finish)
    if reply.delivery.report_usage:
        yield _data({**envelope, "choices": [], "usage": chat_usage(exchange)})
    yield DONE


def chat_stream_error(error: GatewayError, envelope: dict[str, Any] | None = None) -> str:
    """An error once the stream has begun: a chunk with a top-level error, then nothing."""
    choice = {"index": 0, "delta": {"content": ""}, "finish_reason": "error"}
    return _data({**(envelope or {}), "error": error.detail(), "choices": [choice]})


def chat_usage(exchange: Exchange) -> dict[str, Any]:
    usage = exchange.usage
    body: dict[str, Any] = {
        "prompt_tokens": usage.prompt,
        "completion_tokens": usage.completion,
        "total_tokens": usage.total,
        "prompt_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
        "completion_tokens_details": {"reasoning_tokens": usage.reasoning},
    }
    if usage.cost is not None:
        body |= {"cost": float(usage.cost), "is_byok": False}
    return body


def _envelope(exchange: Exchange, kind: str) -> dict[str, Any]:
    return {
        "id": exchange.id,
        "object": kind,
        "created": exchange.created,
        "model": exchange.model,
        "provider": PROVIDER,
    }


def _reasoning(exchange: Exchange) -> dict[str, Any]:
    reply = exchange.reply
    details: list[dict[str, Any]] = []
    if reply.reasoning:
        details.append({"type": "reasoning.text", "text": reply.reasoning})
    if reply.sealed:
        details.append({"type": "reasoning.encrypted", "data": reply.sealed})
    if not details:
        return {}
    numbered = [{**detail, "format": "unknown", "index": i} for i, detail in enumerate(details)]
    return {"reasoning": reply.reasoning or None, "reasoning_details": numbered}


def _call(call: ToolCall, arguments: str) -> dict[str, Any]:
    function = {"name": call.name, "arguments": arguments}
    return {"id": call.id, "type": "function", "function": function}


def _call_fragments(exchange: Exchange) -> Iterator[dict[str, Any]]:
    delivery = exchange.reply.delivery
    for position, call in enumerate(exchange.reply.calls):
        index: dict[str, int] = {}
        if delivery.call_index != "missing":
            index = {"index": 0 if delivery.call_index == "zero" else position}
        yield {**index, **_call(call, "")}
        for part in pieces(call.arguments, ARGUMENT_PIECE):
            if delivery.repeat_ids:
                yield {**index, **_call(call, part)}
            else:
                yield {**index, "function": {"arguments": part}}


def _data(value: dict[str, Any]) -> str:
    return f"data: {json.dumps(value)}\n\n"
