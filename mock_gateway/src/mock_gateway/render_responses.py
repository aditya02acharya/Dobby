"""Write an exchange as /v1/responses, whole or as a stream of typed events."""

import json
from collections.abc import Iterator
from itertools import count
from typing import Any

from .errors import GatewayError
from .exchange import Exchange, pieces
from .render_chat import ARGUMENT_PIECE, BROKEN, PROVIDER, TEXT_PIECE

SEALED = "reasoning.encrypted_content"


# How chat's finish reasons appear here. Any other reason is a completed response.
CUT_SHORT = {"length": "max_output_tokens", "content_filter": "content_filter"}


def responses_body(exchange: Exchange) -> dict[str, Any]:
    ending, finish = exchange.reply.delivery.ending, exchange.reply.finish
    if ending == "error":
        status = "failed"
    elif ending == "silent" or finish in CUT_SHORT:
        status = "incomplete"
    else:
        status = "completed"
    return _response(exchange, status, _output(exchange))


def responses_stream(exchange: Exchange) -> Iterator[str]:
    number = count()

    def event(kind: str, **fields: Any) -> str:
        return _event({"type": kind, "sequence_number": next(number), **fields})

    started = _response(exchange, "in_progress", [])
    yield event("response.created", response=started)
    yield event("response.in_progress", response=started)
    for index, item in enumerate(_output(exchange)):
        where = {"item_id": item["id"], "output_index": index}
        yield event("response.output_item.added", output_index=index, item=_opening(item))
        if item["type"] == "message":
            part = item["content"][0]
            at = {**where, "content_index": 0}
            yield event("response.content_part.added", **at, part={**part, "text": ""})
            for text in pieces(part["text"], TEXT_PIECE):
                yield event("response.output_text.delta", **at, delta=text, logprobs=[])
            if exchange.reply.delivery.ending != "normal" and not exchange.reply.calls:
                break
            yield event("response.output_text.done", **at, text=part["text"], logprobs=[])
            yield event("response.content_part.done", **at, part=part)
        elif item["type"] == "function_call":
            for text in pieces(item["arguments"], ARGUMENT_PIECE):
                yield event("response.function_call_arguments.delta", **where, delta=text)
            yield event(
                "response.function_call_arguments.done",
                **where,
                name=item["name"],
                arguments=item["arguments"],
            )
        yield event("response.output_item.done", output_index=index, item=item)
    if exchange.reply.delivery.ending == "silent":
        return
    final = responses_body(exchange)
    yield event(f"response.{final['status']}", response=final)


def responses_stream_error(error: GatewayError) -> str:
    """An error before any response object exists."""
    return _event(
        {
            "type": "error",
            "sequence_number": 0,
            "code": str(error.code),
            "message": error.message,
            "param": error.param,
        }
    )


def _response(exchange: Exchange, status: str, output: list[dict[str, Any]]) -> dict[str, Any]:
    raw = exchange.request.raw
    report = status != "in_progress" and exchange.reply.delivery.report_usage
    reason = CUT_SHORT.get(exchange.reply.finish)
    return {
        "id": f"resp_{exchange.id.removeprefix('gen-')}",
        "object": "response",
        "created_at": exchange.created,
        "status": status,
        "model": exchange.model,
        "provider": PROVIDER,
        "output": output,
        "error": {"code": "server_error", "message": BROKEN.message}
        if status == "failed"
        else None,
        "incomplete_details": {"reason": reason} if status == "incomplete" and reason else None,
        "instructions": raw.get("instructions"),
        "tools": raw.get("tools") or [],
        "tool_choice": raw.get("tool_choice") or "auto",
        "parallel_tool_calls": exchange.request.parallel_calls,
        "max_output_tokens": exchange.request.max_output,
        "previous_response_id": None,
        "store": False,
        "metadata": raw.get("metadata") or {},
        "usage": _usage(exchange) if report else None,
    }


def _output(exchange: Exchange) -> list[dict[str, Any]]:
    reply = exchange.reply
    key = exchange.id.removeprefix("gen-")
    items: list[dict[str, Any]] = []
    if reply.reasoning or reply.sealed:
        summary = [{"type": "summary_text", "text": reply.reasoning}] if reply.reasoning else []
        item = {"type": "reasoning", "id": f"rs_{key}", "summary": summary}
        if SEALED in (exchange.request.raw.get("include") or []):
            item["encrypted_content"] = reply.sealed or f"sealed-{key}"
        items.append(item)
    if reply.text or not reply.calls:
        content = [{"type": "output_text", "text": reply.text, "annotations": [], "logprobs": []}]
        items.append(
            {
                "type": "message",
                "id": f"msg_{key}",
                "role": "assistant",
                "status": "incomplete" if reply.finish in CUT_SHORT else "completed",
                "content": content,
            }
        )
    for index, call in enumerate(reply.calls):
        items.append(
            {
                "type": "function_call",
                "id": f"fc_{key}{index}",
                "call_id": call.id,
                "name": call.name,
                "arguments": call.arguments,
                "status": "completed",
            }
        )
    return items


def _opening(item: dict[str, Any]) -> dict[str, Any]:
    """An item as first announced, before its content has arrived."""
    match item["type"]:
        case "message":
            return {**item, "status": "in_progress", "content": []}
        case "function_call":
            return {**item, "status": "in_progress", "arguments": ""}
        case _:
            return item


def _usage(exchange: Exchange) -> dict[str, Any]:
    usage = exchange.usage
    body: dict[str, Any] = {
        "input_tokens": usage.prompt,
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
        "output_tokens": usage.completion,
        "output_tokens_details": {"reasoning_tokens": usage.reasoning},
        "total_tokens": usage.total,
    }
    return body if usage.cost is None else {**body, "cost": float(usage.cost), "is_byok": False}


def _event(value: dict[str, Any]) -> str:
    return f"event: {value['type']}\ndata: {json.dumps(value)}\n\n"
