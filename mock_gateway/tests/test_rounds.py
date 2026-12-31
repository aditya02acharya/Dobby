"""The scenario for trying rounds: an instruction is read into lines, and said back."""

import json
from typing import Any

from conftest import Client, chat_tool

SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {"type": "array", "items": {"type": "object"}},
        "limits": {"type": "array", "items": {"type": "string"}},
        "substantial": {"type": "boolean"},
        "deliverables": {"type": "array", "items": {"type": "object"}},
    },
    "required": ["lines", "limits", "substantial", "deliverables"],
}


def _read(client: Client, instruction: str, brief: str = "<brief>\n1. A letter\n</brief>") -> Any:
    text = f"{brief}\n<instruction>\n{instruction}\n</instruction>"
    schema = {"type": "json_schema", "json_schema": {"name": "amend", "schema": SCHEMA}}
    body = {
        "model": "mock/rounds",
        "messages": [{"role": "user", "content": text}],
        "response_format": schema,
    }
    return json.loads(client.chat(body).json()["choices"][0]["message"]["content"])


def test_an_instruction_is_read_sentence_by_sentence(client: Client) -> None:
    found = _read(client, "Also list the depots. Write it in French. Spend at most $2.")
    assert [(each["words"], each["line"]) for each in found["lines"]] == [
        ("Also list the depots.", 0),
        ("Write it in French.", 1),
    ]
    assert found["limits"] == ["Spend at most $2."]


def test_a_short_answer_can_grow(client: Client) -> None:
    grown = _read(client, "Make it a report.", brief="")
    assert (grown["substantial"], len(grown["deliverables"]), len(grown["lines"])) == (True, 1, 1)
    assert not _read(client, "And in 2015?", brief="")["substantial"]


def test_the_letter_says_what_is_in_force(client: Client) -> None:
    text = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
    tools = [chat_tool("write_deliverable", text), chat_tool("submit", {"type": "object"})]
    since = "What people have said since:\n- i1, Ann: Also list the depots.\n- i2, Ann: Use blue."
    since += "\n\nThis instruction was taken back. Undo what only it asked for.\nAnn: Use blue."
    since += "\n\nNew instruction. It counts.\nAnn: Name Dover."
    said = f"<request>\nWrite a letter.\n</request>\n\n{since}"
    messages = [{"role": "user", "content": said}]
    body = {"model": "mock/rounds", "messages": messages, "tools": tools}
    message = client.chat(body).json()["choices"][0]["message"]
    [made] = message["tool_calls"]
    written = json.loads(made["function"]["arguments"])["text"]
    assert "Write a letter." in written
    assert "Since then: Also list the depots." in written
    assert "Since then: Name Dover." in written
    assert "blue" not in written
