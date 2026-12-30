import asyncio
import json
import time
from typing import Any

import pytest
from conftest import OPEN, TOOLS, Client, chat, chat_tool
from openai import APIError, AsyncOpenAI

SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "triage",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"title": {"type": "string"}, "direct": {"type": "boolean"}},
            "required": ["title", "direct"],
            "additionalProperties": False,
        },
    },
}


def fragments(chunks: list[Any]) -> list[dict[str, Any]]:
    return [
        fragment
        for chunk in chunks
        if chunk != "[DONE]" and chunk["choices"]
        for fragment in chunk["choices"][0]["delta"].get("tool_calls", [])
    ]


def test_plain_reply_is_deterministic_and_priced(client: Client) -> None:
    first, second = (client.chat(chat("mock/plain")).json() for _ in range(2))
    assert first["choices"] == second["choices"]
    usage = first["usage"]
    expected = usage["prompt_tokens"] * 1e-6 + usage["completion_tokens"] * 4e-6
    assert usage["cost"] == pytest.approx(expected)


def test_router_reports_the_model_that_answered(client: Client) -> None:
    body = client.chat(chat("mock/router")).json()
    assert body["model"] == "mock/plain"
    assert body["usage"]["cost"] > 0


def test_unpriced_reports_no_cost_and_free_reports_zero(client: Client) -> None:
    assert "cost" not in client.chat(chat("mock/unpriced")).json()["usage"]
    assert client.chat(chat("mock/free")).json()["usage"]["cost"] == 0


def test_structured_output_matches_the_schema(client: Client) -> None:
    body = client.chat(chat("mock/plain", response_format=SCHEMA)).json()
    assert set(json.loads(body["choices"][0]["message"]["content"])) == {"title", "direct"}


def test_forced_tool(client: Client) -> None:
    choice = {"type": "function", "function": {"name": "open"}}
    body = client.chat(chat("mock/plain", tools=TOOLS, tool_choice=choice)).json()
    assert [c["function"]["name"] for c in body["choices"][0]["message"]["tool_calls"]] == ["open"]


@pytest.mark.parametrize(
    "model", ["plain", "faulty-index", "bad-json-args", "loops", "false-done", "slow"]
)
def test_tool_choice_none_is_never_answered_with_a_call(client: Client, model: str) -> None:
    tools = [chat_tool("finish", OPEN)]
    body = chat(f"mock/{model}", "Call finish", tools=tools, tool_choice="none")
    assert "tool_calls" not in next_message(client, body)


def test_required_tool_choice_holds_after_a_tool_result(client: Client) -> None:
    body = chat("mock/plain", tools=TOOLS, tool_choice="required")
    body = follow_up(body, next_message(client, body), "ok")
    assert next_message(client, body)["tool_calls"]


def test_only_whole_tool_names_count_as_a_mention(client: Client) -> None:
    message = next_message(client, chat("mock/plain", "Do some research", tools=TOOLS))
    assert "tool_calls" not in message


def test_output_limit_cuts_the_text(client: Client) -> None:
    choice = client.chat(chat("mock/plain", "word " * 50, max_tokens=5)).json()["choices"][0]
    assert choice["finish_reason"] == "length"
    assert len(choice["message"]["content"]) == 20


def test_faulty_index_puts_both_calls_at_zero(client: Client) -> None:
    sent = fragments(client.chunks(chat("mock/faulty-index", tools=TOOLS)))
    assert {fragment["index"] for fragment in sent} == {0}
    assert len({fragment["id"] for fragment in sent if "id" in fragment}) == 2


def test_missing_index(client: Client) -> None:
    sent = fragments(client.chunks(chat("mock/missing-index", tools=TOOLS)))
    assert len({fragment["id"] for fragment in sent if "id" in fragment}) == 2
    assert not any("index" in fragment for fragment in sent)


def test_repeated_ids(client: Client) -> None:
    sent = fragments(client.chunks(chat("mock/repeated-ids", tools=TOOLS)))
    assert len(sent) > 2
    assert all(fragment["id"] and fragment["function"]["name"] for fragment in sent)


def test_error_with_status_200(client: Client) -> None:
    response = client.chat(chat("mock/error-200"))
    assert response.status_code == 200
    assert response.json()["error"]["code"] == 502
    assert "choices" not in response.json()


def test_midstream_error(client: Client) -> None:
    chunks = client.chunks(chat("mock/midstream-error"))
    assert chunks[1]["choices"][0]["delta"]["content"]
    assert chunks[-1]["error"]["metadata"]["error_type"] == "provider_unavailable"


def test_truncated_stream_never_finishes(client: Client) -> None:
    chunks = client.chunks(chat("mock/truncated"))
    assert "[DONE]" not in chunks
    assert all(chunk["choices"][0]["finish_reason"] is None for chunk in chunks)


def test_no_usage(client: Client) -> None:
    assert "usage" not in client.chat(chat("mock/no-usage")).json()
    assert not any("usage" in c for c in client.chunks(chat("mock/no-usage")) if c != "[DONE]")


@pytest.mark.parametrize(
    ("model", "extra", "status", "words"),
    [
        ("mock/no-tools", {"tools": TOOLS}, 400, "does not support tools"),
        ("mock/no-schema", {"response_format": SCHEMA}, 400, "response_format"),
        ("mock/needs-responses", {"tools": TOOLS}, 400, "Function tools with reasoning_effort"),
        ("mock/overloaded", {}, 529, "overloaded"),
        ("mock/unauthorized-client", {}, 401, "unauthorized client detected"),
        ("mock/context-exceeded", {}, 400, "maximum context length"),
    ],
)
def test_refusals(client: Client, model: str, extra: dict, status: int, words: str) -> None:
    response = client.chat(chat(model, **extra))
    assert response.status_code == status
    assert words in response.json()["error"]["message"]


def test_refusing_models_work_without_the_offending_feature(client: Client) -> None:
    for model in ("mock/no-tools", "mock/no-schema", "mock/needs-responses"):
        assert client.chat(chat(model)).status_code == 200
    with_effort_off = chat("mock/needs-responses", tools=TOOLS, reasoning_effort="none")
    assert client.chat(with_effort_off).status_code == 200


def test_rate_limit_accepts_the_retry(client: Client) -> None:
    body = chat("mock/rate-limited", "only here")
    refused = client.chat(body)
    assert (refused.status_code, refused.headers["retry-after"]) == (429, "1")
    assert client.chat(body).status_code == 200


def test_slow_model_starts_early_and_finishes_late(client: Client) -> None:
    started = time.monotonic()
    body = chat("mock/slow", stream=True)
    with client.http.stream("POST", "/v1/chat/completions", json=body) as response:
        lines = response.iter_lines()
        next(lines)
        first = time.monotonic() - started
        assert list(lines)[-2] == "data: [DONE]"
    assert first < 0.5
    assert time.monotonic() - started >= 1


def test_small_context_is_enforced(client: Client) -> None:
    error = client.chat(chat("mock/small-context", "word " * 8000)).json()["error"]
    assert error["code"] == "context_length_exceeded"


def follow_up(body: dict[str, Any], message: dict[str, Any], result: str) -> dict[str, Any]:
    answers = [
        {"role": "tool", "tool_call_id": call["id"], "content": result}
        for call in message["tool_calls"]
    ]
    return {**body, "messages": [*body["messages"], message, *answers]}


def next_message(client: Client, body: dict[str, Any]) -> dict[str, Any]:
    return client.chat(body).json()["choices"][0]["message"]


def test_bad_arguments_are_corrected_after_an_error(client: Client) -> None:
    body = chat("mock/bad-json-args", tools=TOOLS)
    broken = next_message(client, body)
    with pytest.raises(json.JSONDecodeError):
        json.loads(broken["tool_calls"][0]["function"]["arguments"])
    body = follow_up(body, broken, "Error: invalid JSON")
    fixed = next_message(client, body)
    assert "query" in json.loads(fixed["tool_calls"][0]["function"]["arguments"])
    assert "Done" in next_message(client, follow_up(body, fixed, "ok"))["content"]


def test_loop_repeats_the_call_with_a_new_id(client: Client) -> None:
    body = chat("mock/loops", tools=TOOLS)
    calls = []
    for _ in range(4):
        message = next_message(client, body)
        calls += message["tool_calls"]
        body = follow_up(body, message, "nothing new")
    assert len({json.dumps(call["function"]) for call in calls}) == 1
    assert len({call["id"] for call in calls}) == 4


def test_false_done_uses_no_working_tool(client: Client) -> None:
    message = next_message(client, chat("mock/false-done", tools=TOOLS))
    assert "tool_calls" not in message
    assert "All done" in message["content"]


def test_opaque_reasoning_must_come_back(client: Client) -> None:
    body = chat("mock/needs-reasoning", "Use search", tools=TOOLS)
    message = next_message(client, body)
    assert client.chat(follow_up(body, message, "ok")).status_code == 200
    message.pop("reasoning_details")
    assert client.chat(follow_up(body, message, "ok")).status_code == 400


async def collect(client: Client, model: str) -> str:
    async with AsyncOpenAI(base_url=f"{client.url}/v1", api_key="k", max_retries=0) as sdk:
        stream = await sdk.chat.completions.create(
            model=model, messages=[{"role": "user", "content": "Hi"}], stream=True
        )
        return "".join([c.choices[0].delta.content or "" async for c in stream if c.choices])


def test_openai_sdk_reads_the_stream(client: Client, no_proxy: None) -> None:
    assert asyncio.run(collect(client, "mock/plain")) == "Mock reply to: Hi"
    with pytest.raises(APIError, match="disconnected"):
        asyncio.run(collect(client, "mock/midstream-error"))
