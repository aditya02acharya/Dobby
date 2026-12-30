"""Models that misbehave the way real gateways have been seen to. None needs to know the client."""

import json
from hashlib import sha256
from typing import Any

from ..errors import GatewayError
from ..model import Behaviour, Model
from ..reply import Reply
from ..request import ModelRequest, ToolCall
from ..scripting import answer, call
from ..settings import Settings
from .plain import plain

COMPLETION_TOOLS = ("finish", "done", "complete", "submit", "finalize", "report_done")
OPENING = "Here is the beginning of an answer that the provider will not manage to finish. "


def two_calls(request: ModelRequest) -> Reply:
    """Two parallel tool calls first, then an ordinary answer."""
    if not request.free_to_call or not request.parallel_calls or request.results():
        return plain(request)
    offered = [tool.name for tool in request.tools[:2]]
    names = offered if len(offered) == 2 else offered * 2
    return Reply(calls=tuple(call(request, name) for name in names))


def faulty_index(request: ModelRequest) -> Reply:
    return two_calls(request).delivered(call_index="zero")


def missing_index(request: ModelRequest) -> Reply:
    return two_calls(request).delivered(call_index="missing")


def repeated_ids(request: ModelRequest) -> Reply:
    return two_calls(request).delivered(repeat_ids=True)


def error_200(request: ModelRequest) -> Reply:
    raise GatewayError(
        200, "Upstream provider returned an error.", error_type="provider_unavailable", code=502
    )


def midstream_error(request: ModelRequest) -> Reply:
    return Reply(text=OPENING * 3).delivered(ending="error")


def truncated(request: ModelRequest) -> Reply:
    return Reply(text=OPENING * 3).delivered(ending="silent")


def bad_json_args(request: ModelRequest) -> Reply:
    """Broken arguments once; correct ones after the client reports the problem."""
    if not request.free_to_call:
        return plain(request)
    tool = request.tools[0].name
    good = call(request, tool)
    match len(request.results()):
        case 0:
            return Reply(calls=(ToolCall(tool, '{"unfinished": "text, "count": 3'),))
        case 1:
            return Reply(calls=(good,))
        case _:
            return plain(request)


def no_tools(request: ModelRequest) -> Reply:
    if request.tools:
        raise GatewayError(
            400, "This model does not support tools. Remove 'tools' and try again.", param="tools"
        )
    return plain(request)


def no_schema(request: ModelRequest) -> Reply:
    if request.output:
        raise GatewayError(
            400,
            "This model does not support 'response_format'.",
            param="response_format" if request.wire == "chat" else "text.format",
        )
    return plain(request)


def needs_responses(request: ModelRequest) -> Reply:
    """The GPT-5.6 rule: it fires even without an effort, because the model reasons by default."""
    if request.wire == "chat" and request.tools and request.effort != "none":
        raise GatewayError(
            400,
            f"Function tools with reasoning_effort are not supported for {request.model} in "
            "/v1/chat/completions. Please use /v1/responses instead.",
            error_type="invalid_request_error",
            param="reasoning_effort",
        )
    return plain(request)


def needs_reasoning(request: ModelRequest) -> Reply:
    """Like Gemini and DeepSeek: a tool turn must come back with its opaque reasoning."""
    for message in request.messages:
        if message.tool_calls and _seal(message.tool_calls) not in message.sealed:
            raise GatewayError(
                400, "A tool call is missing the reasoning it was issued with.", param="messages"
            )
    reply = plain(request)
    sealed = _seal(reply.calls) if reply.calls else ""
    return Reply(text=reply.text, calls=reply.calls, sealed=sealed)


def _seal(calls: tuple[ToolCall, ...]) -> str:
    """Depends only on the calls, so it can be verified later without keeping any state."""
    content = json.dumps([[call.name, call.arguments] for call in calls])
    return f"sealed-{sha256(content.encode()).hexdigest()}"


def overloaded(request: ModelRequest) -> Reply:
    raise GatewayError(
        529, "The provider is overloaded. Try again later.", error_type="provider_overloaded"
    )


def unauthorized_client(request: ModelRequest) -> Reply:
    raise GatewayError(
        401,
        "unauthorized client detected, contact support for assistance",
        error_type="unauthorized_client_error",
    )


def context_exceeded(request: ModelRequest) -> Reply:
    raise GatewayError(
        400,
        "This model's maximum context length is 8192 tokens. Please reduce the length of the "
        "messages.",
        error_type="context_length_exceeded",
        code="context_length_exceeded",
        param="messages",
    )


def no_usage(request: ModelRequest) -> Reply:
    return plain(request).delivered(report_usage=False)


def loops(request: ModelRequest) -> Reply:
    """Repeats one call with the same arguments, whatever comes back."""
    if not request.free_to_call:
        return plain(request)
    return Reply(calls=(call(request, request.tools[0].name),))


def false_done(request: ModelRequest) -> Reply:
    """Claims success at once. The claim must never be enough to complete a job."""
    claim = "All done. I met every requirement, verified the sources and passed all checks."
    if request.wanted_schema is not None or request.output:
        return answer(request, yes=True)
    finish = request.offers(*COMPLETION_TOOLS)
    if finish and request.free_to_call and not request.results(finish):
        return Reply(text=claim, calls=(call(request, finish, yes=True, summary=claim),))
    return Reply(text=claim)


class RateLimited:
    """Refuses the first attempt of each request and accepts the retry."""

    def __init__(self) -> None:
        self.refused: set[str] = set()

    def __call__(self, request: ModelRequest) -> Reply:
        key = json.dumps(request.raw, sort_keys=True)
        if key in self.refused:
            self.refused.remove(key)
            return plain(request)
        self.refused.add(key)
        raise GatewayError(
            429,
            "Rate limit exceeded. Retry after 1 second.",
            error_type="rate_limit_exceeded",
            headers={"Retry-After": "1"},
        )


class Slow:
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds

    def __call__(self, request: ModelRequest) -> Reply:
        reply = plain(request)
        padding = " This answer arrives slowly." * 10 if reply.text and not request.output else ""
        return Reply(text=reply.text + padding, calls=reply.calls).delivered(seconds=self.seconds)


def models(settings: Settings) -> list[Model]:
    def fault(name: str, title: str, description: str, respond: Behaviour, **changes: Any) -> Model:
        return Model(f"mock/{name}", f"Mock: {title}", description, respond, **changes)

    return [
        fault("faulty-index", "Faulty index", "Parallel calls all at index 0.", faulty_index),
        fault("missing-index", "Missing index", "Parallel calls without index.", missing_index),
        fault("repeated-ids", "Repeated ids", "Id and name in every fragment.", repeated_ids),
        fault("error-200", "Error 200", "An error body with HTTP status 200.", error_200),
        fault("midstream-error", "Mid-stream error", "Fails after some text.", midstream_error),
        fault("truncated", "Truncated", "Stops without a finish reason or [DONE].", truncated),
        fault("bad-json-args", "Bad arguments", "First tool call is broken JSON.", bad_json_args),
        fault("no-tools", "No tools", "400 when tools are given.", no_tools, tools=False),
        fault("no-schema", "No schema", "400 on response_format.", no_schema, structured=False),
        fault(
            "needs-responses",
            "Needs Responses",
            "400 on chat completions with tools, like GPT-5.6. Works on /v1/responses.",
            needs_responses,
            reasoning=True,
        ),
        fault(
            "needs-reasoning",
            "Needs reasoning",
            "400 when a tool turn comes back without its opaque reasoning.",
            needs_reasoning,
            reasoning=True,
        ),
        fault("slow", "Slow", "Takes a while; see MOCK_SLOW_SECONDS.", Slow(settings.slow_seconds)),
        fault("rate-limited", "Rate limited", "429 first, then succeeds.", RateLimited()),
        fault("overloaded", "Overloaded", "Always 529.", overloaded),
        fault("no-usage", "No usage", "Never reports token usage.", no_usage),
        fault(
            "unauthorized-client",
            "Unauthorized client",
            "401 for the client, not the key, like AgentRouter.",
            unauthorized_client,
        ),
        fault("context-exceeded", "Context exceeded", "Always too long.", context_exceeded),
        fault("loops", "Loops", "Repeats the same tool call for ever.", loops),
        fault("false-done", "False done", "Claims completion without doing work.", false_done),
    ]
