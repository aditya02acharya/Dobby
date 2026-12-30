"""An answer as either API gave it, before anything is made of it."""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from dobby.budget.prices import read_price

from .json_schema import is_json_object
from .types import Usage

# Finishes by which gateways say that something went wrong in the middle.
_BROKEN_OFF = frozenset(
    {
        "abort",
        "cancelled",
        "error",
        "failed",
        "insufficient_system_resource",
        "malformed_function_call",
        "network_error",
    }
)
_MOST = 2**31  # what the ledger can hold; a larger count is a mistake of the gateway


@dataclass
class RawCall:
    id: str = ""
    name: str = ""
    arguments: str = ""  # JSON text that may be broken or cut off
    extra: dict[str, Any] = field(default_factory=dict)  # Google: the thought behind the call


@dataclass
class Answer:
    text: str = ""
    refusal: str = ""
    reasoning: str = ""
    calls: list[RawCall] = field(default_factory=list)
    finish: str | None = None  # in lower case; None: it did not say
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    provider: str = ""
    generation_id: str = ""
    error: dict[str, Any] | None = None
    message: dict[str, Any] = field(default_factory=dict)  # private parts to send back
    # What to send back as it was, in the form of the Responses or the Messages API.
    items: list[dict[str, Any]] = field(default_factory=list)
    reached_end: bool = False  # something came that only comes at the end
    stream_closed: bool = False  # the gateway ended its stream with [DONE]

    @property
    def is_whole(self) -> bool:
        if self.finish in _BROKEN_OFF:
            return False
        if self.finish is not None or self.reached_end:
            return True
        # Some gateways give no finish and no usage, and close the stream in good order. That is
        # an answer if nothing in it is half-written. A connection that only breaks never says so.
        return self.stream_closed and self._is_finished_work()

    def _is_finished_work(self) -> bool:
        calls_are_whole = all(
            call.name and (not call.arguments.strip() or is_json_object(call.arguments))
            for call in self.calls
        )
        return calls_are_whole and bool(self.calls or self.text.strip())


def read_usage(body: object) -> Usage | None:
    """Tokens and cost in the words of either API."""
    if not isinstance(body, dict):
        return None
    incoming = _count(body, "prompt_tokens", "input_tokens")
    outgoing = _count(body, "completion_tokens", "output_tokens")
    if incoming is None and outgoing is None:
        return None
    read = _details(body, "prompt_tokens_details", "input_tokens_details")
    written = _details(body, "completion_tokens_details", "output_tokens_details")
    return Usage(
        input_tokens=incoming or 0,
        cached_tokens=_count(read, "cached_tokens") or 0,
        cache_write_tokens=_count(read, "cache_write_tokens", "cache_creation_tokens") or 0,
        output_tokens=outgoing or 0,
        reasoning_tokens=_count(written, "reasoning_tokens") or 0,
        cost_usd=read_cost(body),
        reported=True,
    )


def read_cost(body: dict[str, Any]) -> Decimal | None:
    cost = read_price(body.get("cost"))
    if cost is not None and body.get("is_byok"):
        # With a person's own provider key, `cost` is only the gateway's fee.
        details = _details(body, "cost_details")
        cost += read_price(details.get("upstream_inference_cost")) or Decimal(0)
    return cost


def as_text(value: object) -> str:
    """Arguments are JSON text, but some servers send them as an object."""
    if isinstance(value, str):
        return value
    return "" if value is None else json.dumps(value, ensure_ascii=False)


def as_object(value: object) -> dict[str, Any]:
    """`value`, or nothing when a gateway sent something else in this place."""
    return value if isinstance(value, dict) else {}


def objects(value: object) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _count(body: dict[str, Any], *names: str) -> int | None:
    values = (body.get(name) for name in names)
    return next((v for v in values if type(v) is int and 0 <= v < _MOST), None)


def _details(body: dict[str, Any], *names: str) -> dict[str, Any]:
    return next((body[name] for name in names if isinstance(body.get(name), dict)), {})
