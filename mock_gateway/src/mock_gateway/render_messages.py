"""Write an exchange as Anthropic's /v1/messages, whole or as a stream."""

import json
from collections.abc import Iterator
from typing import Any

from .errors import GatewayError
from .exchange import Exchange, pieces

PIECE = 24
STOPS = {"stop": "end_turn", "tool_calls": "tool_use", "length": "max_tokens"}
KINDS = {
    400: "invalid_request_error", 401: "authentication_error", 402: "billing_error",
    403: "permission_error", 404: "not_found_error", 413: "request_too_large",
    429: "rate_limit_error", 529: "overloaded_error",
}  # fmt: skip


def messages_body(exchange: Exchange) -> dict[str, Any]:
    return {
        **_opening(exchange),
        "content": _blocks(exchange),
        "stop_reason": _stop(exchange),
        "stop_details": _details(exchange),
        "usage": _usage(exchange, done=True),
    }


def messages_stream(exchange: Exchange) -> Iterator[str]:
    message = _opening(exchange) | {"content": [], "stop_reason": None}
    yield _event("message_start", message=message | {"usage": _usage(exchange, done=False)})
    yield _event("ping")
    for index, block in enumerate(_blocks(exchange)):
        empty, deltas = _taken_apart(block)
        yield _event("content_block_start", index=index, content_block=empty)
        for delta in deltas:
            yield _event("content_block_delta", index=index, delta=delta)
        yield _event("content_block_stop", index=index)
    match exchange.reply.delivery.ending:
        case "silent":
            return
        case "error":
            yield messages_stream_error(GatewayError(529, "Overloaded"))
            return
    end = {"stop_reason": _stop(exchange), "stop_details": _details(exchange)}
    yield _event("message_delta", delta=end, usage=_usage(exchange, done=True))
    yield _event("message_stop")


def messages_stream_error(error: GatewayError) -> str:
    return _event("error", error=messages_error(error)["error"])


def messages_error(error: GatewayError) -> dict[str, Any]:
    kind = KINDS.get(error.status, "api_error")
    return {
        "type": "error",
        "error": {"type": kind, "message": error.message},
        "request_id": "req_mock",
    }


def _opening(exchange: Exchange) -> dict[str, Any]:
    return {
        "id": exchange.id.replace("gen-", "msg_"),
        "type": "message",
        "role": "assistant",
        "model": exchange.model,
    }


def _blocks(exchange: Exchange) -> list[dict[str, Any]]:
    reply = exchange.reply
    blocks: list[dict[str, Any]] = []
    if reply.sealed:
        blocks.append({"type": "thinking", "thinking": reply.reasoning, "signature": reply.sealed})
    if reply.text:
        blocks.append({"type": "text", "text": reply.text})
    for call in reply.calls:
        blocks.append({"type": "tool_use", "id": call.id, "name": call.name, "input": call.parsed})
    return blocks


def _taken_apart(block: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    match block["type"]:
        case "text":
            deltas = [{"type": "text_delta", "text": p} for p in pieces(block["text"], PIECE)]
            return block | {"text": ""}, deltas
        case "thinking":
            thought = pieces(block["thinking"], PIECE)
            deltas = [{"type": "thinking_delta", "thinking": part} for part in thought]
            signature = {"type": "signature_delta", "signature": block["signature"]}
            return {"type": "thinking", "thinking": "", "signature": ""}, [*deltas, signature]
        case _:
            parts = ["", *pieces(json.dumps(block["input"]), PIECE)]
            deltas = [{"type": "input_json_delta", "partial_json": part} for part in parts]
            return block | {"input": {}}, deltas


def _stop(exchange: Exchange) -> str:
    return STOPS.get(exchange.reply.finish, exchange.reply.finish)


def _details(exchange: Exchange) -> dict[str, Any] | None:
    if exchange.reply.finish != "refusal":
        return None
    return {"type": "refusal", "category": "cyber", "explanation": "This was declined."}


def _usage(exchange: Exchange, *, done: bool) -> dict[str, Any]:
    usage = exchange.usage
    return {
        "input_tokens": usage.prompt - usage.cache_read - usage.cache_written,
        "cache_read_input_tokens": usage.cache_read,
        "cache_creation_input_tokens": usage.cache_written,
        "output_tokens": usage.completion if done else 1,
        "output_tokens_details": {"thinking_tokens": usage.reasoning if done else 0},
    }


def _event(kind: str, **values: Any) -> str:
    return f"event: {kind}\ndata: {json.dumps({'type': kind, **values})}\n\n"
