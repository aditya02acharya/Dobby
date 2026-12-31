"""Well-behaved models that differ only in what they publish about themselves."""

import re

from ..model import USUAL_PRICE, Model
from ..reply import Reply
from ..request import ModelRequest
from ..scripting import answer, call, excerpt
from ..settings import Settings
from ..usage import Price


def plain(request: ModelRequest) -> Reply:
    """Do the obvious thing: fill a schema, call the tools that were asked for, or talk."""
    if request.wanted_schema is not None or request.output:
        return answer(request)
    must_call = request.tool_choice.mode == "required"
    if must_call or (request.free_to_call and request.messages[-1].role != "tool"):
        mentioned = set(re.findall(r"[\w-]+", request.last_user))
        named = [tool.name for tool in request.tools if tool.name in mentioned]
        if not named and must_call:
            named = [request.tools[0].name]
        if named:
            allowed = named if request.parallel_calls else named[:1]
            return Reply(calls=tuple(call(request, name) for name in allowed))
    if results := request.results():
        said = "; ".join(f"{result.name} returned: {excerpt(result.text)}" for result in results)
        return Reply(text=f"Done. {said}")
    return Reply(text=f"Mock reply to: {excerpt(request.last_user)}")


def thoughtful(request: ModelRequest) -> Reply:
    reply = plain(request)
    return Reply(text=reply.text, calls=reply.calls, reasoning="Considering what was asked.")


def models(settings: Settings) -> list[Model]:
    return [
        Model(
            id="mock/plain",
            name="Mock: Plain",
            description="Well behaved. Fills schemas, calls tools named in the last user message.",
            respond=plain,
            vision=True,
        ),
        Model(
            id="mock/reasoning",
            name="Mock: Reasoning",
            description="Like Plain, and also returns its reasoning.",
            respond=thoughtful,
            price=Price("0.000002", "0.00001"),
            reasoning=True,
        ),
        Model(
            id="mock/router",
            name="Mock: Router",
            description='Publishes "-1" as its price, like openrouter/auto. Answers as Plain.',
            respond=plain,
            price=Price("-1", "-1"),
            answers_as="mock/plain",
            billed_at=USUAL_PRICE,
        ),
        Model(
            id="mock/unpriced",
            name="Mock: Unpriced",
            description="Publishes no price and reports no cost.",
            respond=plain,
            price=None,
        ),
        Model(
            id="mock/free",
            name="Mock: Free",
            description="Has a real price of zero, which is not the same as an unknown price.",
            respond=plain,
            price=Price("0", "0"),
        ),
        Model(
            id="mock/small-context",
            name="Mock: Small context",
            description="Rejects anything over 8,192 tokens. For testing small windows.",
            respond=plain,
            context_tokens=8_192,
            max_output_tokens=2_048,
        ),
    ]
