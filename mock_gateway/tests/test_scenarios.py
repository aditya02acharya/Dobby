import json
from typing import Any

import pytest
from conftest import SEARCH, Client, chat, chat_tool
from jsonschema import Draft202012Validator

from mock_gateway.model import Model
from mock_gateway.parse_chat import parse_chat
from mock_gateway.schema_fill import fill
from mock_gateway.scripting import answer, call, use
from mock_gateway.testing import running_gateway


def test_example_scenario_researches_the_fixture_web(client: Client) -> None:
    """The scenario is steered only by tools and results, with real searches in between."""
    url = {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}
    tools = [chat_tool("web_search", SEARCH), chat_tool("open", url)]
    messages: list[dict[str, Any]] = [{"role": "user", "content": "How many electric buses?"}]
    opened = []
    for _ in range(5):
        body = {"model": "mock/research", "messages": messages, "tools": tools}
        message = client.chat(body).json()["choices"][0]["message"]
        messages.append(message)
        if "tool_calls" not in message:
            break
        for made in message["tool_calls"]:
            arguments = json.loads(made["function"]["arguments"])
            if made["function"]["name"] == "web_search":
                query = {"q": arguments["query"], "format": "json"}
                result = client.http.get("/search", params=query).text
            else:
                result = client.http.get(arguments["url"]).text
                opened.append(arguments["url"])
            messages.append({"role": "tool", "tool_call_id": made["id"], "content": result})
    assert len(opened) == 2
    assert messages[-1]["content"].startswith("104 electric buses")


DEEP = {
    "$defs": {
        "Kind": {"enum": ["report", "answer"], "type": "string"},
        "Clause": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 12},
                "weight": {"type": "number", "exclusiveMinimum": 0, "maximum": 1},
                "kind": {"$ref": "#/$defs/Kind"},
            },
            "required": ["text", "weight", "kind"],
            "additionalProperties": False,
        },
    },
    "type": "object",
    "properties": {
        "clauses": {"type": "array", "minItems": 2, "items": {"$ref": "#/$defs/Clause"}},
        "due": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]},
        "lead": {"anyOf": [{"$ref": "#/$defs/Clause"}, {"type": "null"}]},
        "note": {"type": ["string", "null"]},
    },
    "required": ["clauses", "due", "lead", "note"],
    "additionalProperties": False,
}


@pytest.mark.parametrize(
    "known",
    [
        {},
        {"clauses": [{"text": "Cite every figure"}], "note": "hello"},
        {"lead": {"kind": "answer"}, "due": "2027-01-01"},
        {"clauses": "wrong type", "renamed_field": 1, "note": 5},
    ],
)
def test_fill_is_always_valid(known: dict[str, Any]) -> None:
    Draft202012Validator(DEEP).validate(fill(DEEP, known))


def test_fill_keeps_what_the_scenario_knows() -> None:
    filled = fill(DEEP, {"clauses": [{"text": "Cite every figure"}], "lead": {"kind": "answer"}})
    assert filled["clauses"][0]["text"] == "Cite every figure"
    assert len(filled["clauses"]) == 2
    assert filled["lead"]["kind"] == "answer"


@pytest.mark.parametrize(
    "limits",
    [
        {"type": "integer", "exclusiveMinimum": 0, "maximum": 1},
        {"type": "integer", "minimum": 0.5},
        {"type": "integer", "minimum": 7, "multipleOf": 5},
        {"type": "number", "exclusiveMaximum": 1},
        {"type": "number", "exclusiveMinimum": 0, "exclusiveMaximum": 0.2},
        {"type": "number", "maximum": -3},
        {"type": "string", "pattern": "^c[0-9]+$", "examples": ["c12"]},
    ],
)
def test_neutral_values_respect_limits(limits: dict[str, Any]) -> None:
    Draft202012Validator(limits).validate(fill(limits))


def test_fill_says_what_it_cannot_do() -> None:
    schema = {"type": "object", "properties": {"id": {"type": "string", "pattern": "^c[0-9]+$"}}}
    assert fill(schema, {"id": "c1"}) == {"id": "c1"}
    with pytest.raises(ValueError, match=r"\$\.id"):
        fill({**schema, "required": ["id"]})


def test_fields_may_be_named_like_the_helpers_own_arguments() -> None:
    names = {"request": "a", "tool": "b"}
    schema = {"type": "object", "properties": {name: {"type": "string"} for name in names}}
    tools = [chat_tool("search", schema)]
    request = parse_chat({"messages": [{"role": "user", "content": "x"}], "tools": tools})
    assert json.loads(call(request, "search", request="a", tool="b").arguments) == names
    assert json.loads(answer(request, request="a", tool="b").text) == names


def test_a_broken_scenario_says_so() -> None:
    model = Model("mock/broken", "Broken", "", lambda request: use(request, "missing"))
    with running_gateway(extra_models=[model]) as url:
        response = Client(url).chat(chat(model.id))
    assert response.status_code == 500
    assert "called 'missing'" in response.json()["error"]["message"]


def test_prompt_marker_and_unknown_tool() -> None:
    request = parse_chat(
        {"messages": [{"role": "system", "content": "<!-- prompt: triage@3 -->\nDo it."}]}
    )
    assert request.prompt == ("triage", "3")
    with pytest.raises(LookupError, match="tools on offer are: none"):
        call(request, "search")
