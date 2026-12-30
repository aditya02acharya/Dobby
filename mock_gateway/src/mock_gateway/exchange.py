"""Turn a reply into a finished exchange: ids, output limit, usage."""

import json
import time
from dataclasses import dataclass, replace
from hashlib import sha256

from .model import Model
from .reply import Reply
from .request import ModelRequest
from .usage import CHARACTERS_PER_TOKEN, Usage, measure


@dataclass(frozen=True)
class Exchange:
    """A finished reply with everything the wire formats need."""

    id: str
    created: int
    model: str  # the model that answered; differs from the request for routers
    request: ModelRequest
    reply: Reply
    usage: Usage


def finish_exchange(model: Model, request: ModelRequest, reply: Reply) -> Exchange:
    seed = sha256(json.dumps(request.raw, sort_keys=True).encode()).hexdigest()
    reply = _limit(request, reply)
    # Derived from the conversation: the same request always gets the same ids, and a longer
    # conversation gets new ones.
    calls = tuple(
        call if call.id else replace(call, id=f"call_{seed[:20]}{index}")
        for index, call in enumerate(reply.calls)
    )
    reply = replace(reply, calls=calls, finish=reply.finish or ("tool_calls" if calls else "stop"))
    return Exchange(
        id=f"gen-{seed[:24]}",
        created=int(time.time()),
        model=model.answers_as or model.id,
        request=request,
        reply=reply,
        usage=measure(request, reply.text, calls, reply.reasoning, model.billed_at or model.price),
    )


def _limit(request: ModelRequest, reply: Reply) -> Reply:
    """Cut text at the requested maximum, as a real model stops mid-sentence."""
    allowed = (request.max_output or 0) * CHARACTERS_PER_TOKEN
    if not allowed or len(reply.text) <= allowed:
        return reply
    return replace(reply, text=reply.text[:allowed], calls=(), finish="length")


def pieces(text: str, size: int) -> list[str]:
    """Fragments of a stream."""
    return [text[start : start + size] for start in range(0, len(text), size)]
