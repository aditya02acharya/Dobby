import json
from typing import Any

import pytest
from conftest import SEARCH, Client, chat, chat_tool

CALL = {"id": "a", "type": "function", "function": {"name": "search", "arguments": "{}"}}
ASSISTANT = {"role": "assistant", "content": None, "tool_calls": [CALL]}
USER = {"role": "user", "content": "x"}
LOOSE = {"type": "object", "properties": {"q": {"type": "string"}}}

DANGLING = {"type": "object", "properties": {"q": {"$ref": "#/$defs/Gone"}}}
CIRCULAR = {**DANGLING, "$defs": {"Gone": {"$ref": "#/$defs/Gone"}}}
UNTYPED = {
    "type": "object",
    "properties": {"q": {"description": "anything"}},
    "required": ["q"],
    "additionalProperties": False,
}


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"messages": [USER, ASSISTANT, USER]}, "followed by a result"),
        ({"messages": [USER, ASSISTANT]}, "followed by a result"),
        ({"messages": [{"role": "tool", "tool_call_id": "a", "content": "x"}]}, "does not answer"),
        ({"messages": []}, "non-empty array"),
        ({"tools": [chat_tool("bad name", SEARCH)]}, "Invalid tool name"),
        ({"tools": [chat_tool("search", SEARCH)] * 2}, "must be unique"),
        ({"tools": [chat_tool("search", LOOSE, strict=True)]}, "additionalProperties"),
        ({"tools": [chat_tool("search", {"type": "array"})]}, "type 'object'"),
        ({"tools": [chat_tool("search", DANGLING)]}, "points to nothing"),
        ({"tools": [chat_tool("search", CIRCULAR)]}, "refers to itself"),
        ({"tools": [chat_tool("search", UNTYPED, strict=True)]}, "must have a 'type'"),
        ({"tools": []}, "too short"),
        ({"tool_choice": "required"}, "only allowed when"),
        ({"parallel_tool_calls": False}, "only allowed when"),
        ({"response_format": {"type": "json_object"}}, "the word 'json'"),
    ],
)
def test_requests_a_real_provider_rejects(client: Client, change: dict[str, Any], words: str):
    response = client.chat({**chat("mock/plain"), **change})
    assert response.status_code == 400
    assert words in response.json()["error"]["message"]


def test_body_must_be_json(client: Client) -> None:
    response = client.http.post("/v1/chat/completions", content=b"{nope")
    assert response.status_code == 400


CHAT_MISTAKES = [
    {"messages": "x"},
    {"messages": ["x"]},
    {"messages": [USER, {**ASSISTANT, "tool_calls": ["x"]}]},
    {"messages": [USER, {**ASSISTANT, "tool_calls": [{"id": "a", "function": "x"}]}]},
    {"messages": [USER, {"role": "assistant", "content": "x", "reasoning_details": ["x"]}]},
    {"messages": [{"role": "user", "content": "\ud800"}]},
    {"reasoning": "high"},
    {"tools": "x"},
    {"tools": ["x"]},
    {"tools": [chat_tool("search", SEARCH)], "tool_choice": {"type": "function", "function": "x"}},
    {"max_tokens": "5"},
    {"max_tokens": -1},
    {"max_tokens": True},
    {"response_format": "json"},
]
RESPONSES_MISTAKES = [
    {"input": ["x"]},
    {"input": [{"type": "function_call", "call_id": 1, "name": "x", "arguments": "{}"}]},
    {"text": "x"},
    {"text": {"format": "x"}},
    {"reasoning": "high"},
    {"tools": ["x"]},
    {"max_output_tokens": "5"},
]


@pytest.mark.parametrize("change", CHAT_MISTAKES)
def test_wrong_types_are_the_clients_fault_on_chat(client: Client, change: dict[str, Any]) -> None:
    """A 500 would look like an outage worth retrying."""
    body = json.dumps({**chat("mock/plain"), **change})
    response = client.http.post("/v1/chat/completions", content=body)
    assert response.status_code == 400
    assert response.json()["error"]["message"]


@pytest.mark.parametrize("change", RESPONSES_MISTAKES)
def test_wrong_types_are_the_clients_fault_on_responses(
    client: Client, change: dict[str, Any]
) -> None:
    assert client.responses({"model": "mock/plain", "input": "x", **change}).status_code == 400
