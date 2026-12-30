import asyncio
import json
from typing import Any

import pytest
from conftest import OPEN, SEARCH, Client, events
from openai import AsyncOpenAI

TOOLS: list[Any] = [
    {"type": "function", "name": "search", "parameters": SEARCH, "strict": False},
    {"type": "function", "name": "open", "parameters": OPEN, "strict": False},
]


def ask(model: str, question: str = "Use search and open", **extra: Any) -> dict[str, Any]:
    return {"model": model, "input": question, "store": False, **extra}


def kinds(client: Client, body: dict[str, Any]) -> list[str]:
    return [e["type"] for e in events(client.responses({**body, "stream": True}).text)]


def test_tool_loop_with_replayed_reasoning(client: Client) -> None:
    include = ["reasoning.encrypted_content"]
    body = ask("mock/needs-reasoning", tools=TOOLS, include=include)
    first = client.responses(body).json()
    calls = [item for item in first["output"] if item["type"] == "function_call"]
    assert [call["name"] for call in calls] == ["search", "open"]
    outputs = [
        {"type": "function_call_output", "call_id": call["call_id"], "output": "found"}
        for call in calls
    ]
    question = {"role": "user", "content": "Use search and open"}
    complete = {**body, "input": [question, *first["output"], *outputs]}
    assert "found" in client.responses(complete).json()["output"][-1]["content"][0]["text"]
    without_reasoning = {**body, "input": [question, *calls, *outputs]}
    assert client.responses(without_reasoning).status_code == 400


def test_needs_responses_works_here(client: Client) -> None:
    body = client.responses(ask("mock/needs-responses", tools=TOOLS)).json()
    assert body["status"] == "completed"
    assert body["usage"]["cost"] > 0


def test_structured_output(client: Client) -> None:
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
    text = {"format": {"type": "json_schema", "name": "count", "schema": schema}}
    body = client.responses(ask("mock/plain", text=text)).json()
    assert isinstance(json.loads(body["output"][0]["content"][0]["text"])["n"], int)


def test_only_the_stateless_form_is_accepted(client: Client) -> None:
    for extra in ({"store": True}, {"previous_response_id": "resp_1"}):
        assert client.responses({**ask("mock/plain"), **extra}).status_code == 400


def test_streams_end_as_the_fault_says(client: Client) -> None:
    assert kinds(client, ask("mock/plain"))[-1] == "response.completed"
    assert kinds(client, ask("mock/midstream-error"))[-1] == "response.failed"
    assert kinds(client, ask("mock/truncated"))[-1] == "response.output_text.delta"


@pytest.mark.parametrize("model", ["mock/plain", "mock/reasoning"])
def test_openai_sdk_reads_the_stream(client: Client, no_proxy: None, model: str) -> None:
    async def run() -> Any:
        async with (
            AsyncOpenAI(base_url=f"{client.url}/v1", api_key="k") as sdk,
            sdk.responses.stream(
                model=model, input="Use search", tools=TOOLS, store=False
            ) as stream,
        ):
            return await stream.get_final_response()

    final = asyncio.run(run())
    assert final.output[-1].name == "search"
    assert final.usage.input_tokens > 0
