from typing import Any

import httpx2
import pytest

from dobby.gateway.errors import (
    ClientNotAllowed,
    ContentRefused,
    ContextOverflow,
    Feature,
    KeyRejected,
    ModelError,
    ModelNotAllowed,
    ModelUnavailable,
    NoPrivateProvider,
    PaymentRequired,
)
from dobby.gateway.explanations import explain
from dobby.gateway.failures import from_response
from dobby.gateway.rejections import find_rejection

TOOLS = {"tools": [{}], "messages": []}


def refusal(status: int, message: str, **more: Any) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"message": message, **more}})


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (refusal(401, "unauthorized client detected, contact support"), ClientNotAllowed),
        (refusal(403, "Unauthorized client"), ClientNotAllowed),
        (refusal(401, "Incorrect API key provided"), KeyRejected),
        (refusal(403, "This key has no access to the model"), ModelNotAllowed),
        (refusal(402, "Insufficient credits"), PaymentRequired),
        (refusal(429, "Quota", code="insufficient_quota"), PaymentRequired),
        (refusal(429, "Slow down"), ModelUnavailable),
        (refusal(503, "Overloaded"), ModelUnavailable),
        (refusal(400, "x", code="context_length_exceeded"), ContextOverflow),
        (refusal(400, "This model's maximum context length is 8192 tokens."), ContextOverflow),
        (refusal(403, "Flagged", metadata={"error_type": "content_policy"}), ContentRefused),
        (refusal(404, "No endpoints found matching your data policy"), NoPrivateProvider),
        (refusal(400, "Something else"), ModelError),
        (httpx2.Response(502, text="<html>Bad gateway</html>"), ModelUnavailable),
    ],
)
def test_refusals_are_told_apart(response: httpx2.Response, expected: type[Exception]) -> None:
    error = explain(
        from_response(response), gateway="G", base_url="https://g.example/v1", model="M"
    )
    assert type(error) is expected


def test_what_the_provider_really_said_is_quoted() -> None:
    failure = from_response(
        refusal(400, "Provider returned error", metadata={"raw": "tools: too many"})
    )
    assert "tools: too many" in failure.message


@pytest.mark.parametrize(
    ("status", "message", "body", "expected"),
    [
        (404, "No endpoints found that support tool use", TOOLS, Feature.TOOLS),
        (400, "registry.example/m does not support tools", TOOLS, Feature.TOOLS),
        (
            400,
            '"auto" tool choice requires --enable-auto-tool-choice and --tool-call-parser',
            TOOLS,
            Feature.TOOLS,
        ),
        (
            400,
            "Function tools with reasoning_effort are not supported in /v1/chat/completions. "
            "Please use /v1/responses instead.",
            TOOLS | {"reasoning_effort": "low"},
            Feature.CHAT,
        ),
        (
            400,
            "Unsupported parameter: 'max_tokens' is not supported with this model. Use "
            "'max_completion_tokens' instead.",
            {"max_tokens": 5},
            Feature.MAX_TOKENS,
        ),
        (
            400,
            "'temperature' does not support 0.2 with this model. Only the default (1) value is "
            "supported.",
            {"temperature": 0.2},
            Feature.TEMPERATURE,
        ),
        (
            400,
            "This response_format type is unavailable now: not supported",
            {"response_format": {"type": "json_schema"}},
            Feature.SCHEMA,
        ),
        (
            404,
            "No endpoints found that can handle the requested parameters.",
            TOOLS | {"temperature": 1, "response_format": {"type": "json_schema"}},
            Feature.TEMPERATURE,
        ),
        (400, "The messages are wrong", TOOLS, None),
        (400, "temperature is not supported", TOOLS, None),  # it was not sent
        (429, "tools are not supported", TOOLS, None),
    ],
)
def test_the_refused_part_of_a_request_is_found(
    status: int, message: str, body: dict[str, Any], expected: Feature | None
) -> None:
    found = find_rejection(from_response(refusal(status, message)), "chat", body)
    assert (found.feature if found else None) == expected
