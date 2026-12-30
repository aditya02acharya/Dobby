"""The rules that the imitations of providers hold a client to."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from conftest import SEARCH, events

from mock_gateway.providers import anthropic, azure, bedrock, google, tokens
from mock_gateway.providers.company import Company
from mock_gateway.providers.thinking import BINDING
from mock_gateway.testing import running

HEADERS = {"x-api-key": anthropic.KEY, "anthropic-version": "2026-10-21"}
TOOLS = [{"name": "search", "description": "", "input_schema": SEARCH}]


def says(*blocks: dict[str, Any], role: str = "user") -> dict[str, Any]:
    return {"role": role, "content": list(blocks)}


def words(text: str, **more: Any) -> dict[str, Any]:
    return {"type": "text", "text": text, **more}


@pytest.fixture
def claude() -> Any:
    with running(anthropic.Anthropic().app()) as url:
        http = httpx2.Client(base_url=url, headers=HEADERS, trust_env=False)

        def ask(messages: list[dict[str, Any]], **more: Any) -> httpx2.Response:
            headers = more.pop("headers", {})
            body = {"model": anthropic.THINKER, "max_tokens": 1_000, "messages": messages}
            return http.post("/v1/messages", json={**body, **more}, headers=headers)

        yield ask


type Ask = Callable[..., httpx2.Response]


def test_a_thought_comes_back_unchanged_and_in_its_place(claude: Ask) -> None:
    question = says(words("Please search"))
    answer = claude([question], tools=TOOLS).json()
    assert [block["type"] for block in answer["content"]] == ["thinking", "tool_use"]
    call = answer["content"][1]
    result = {"type": "tool_result", "tool_use_id": call["id"], "content": [words("Found")]}
    said = says(*answer["content"], role="assistant")
    assert claude([question, said, says(result)], tools=TOOLS).status_code == 200

    forged = json.loads(json.dumps(said))
    forged["content"][0]["thinking"] = "Something else"
    refused = claude([question, forged, says(result)], tools=TOOLS)
    assert "Invalid `signature`" in refused.json()["error"]["message"]

    moved = [says(words("Please search again")), said, says(result)]
    assert "bound to a different" in claude(moved, tools=TOOLS).json()["error"]["message"]
    drop = {
        "type": "adaptive",
        "block_binding": {"prefix_mismatch_behavior": "drop_block"},
    }
    assert claude(moved, tools=TOOLS, thinking=drop).status_code == 400, "without its header"
    beta = {"anthropic-beta": BINDING}
    assert claude(moved, tools=TOOLS, thinking=drop, headers=beta).status_code == 200


def test_only_what_was_marked_is_read_from_the_cache(claude: Ask) -> None:
    marked = words("Long " * 200, cache_control={"type": "ephemeral"})
    first = claude([says(marked, words("One"))]).json()["usage"]
    second = claude([says(marked, words("Two"))]).json()["usage"]
    assert (first["cache_read_input_tokens"], second["cache_creation_input_tokens"]) == (0, 0)
    assert second["cache_read_input_tokens"] == first["cache_creation_input_tokens"] > 200


@pytest.mark.parametrize(
    "change",
    [
        {"temperature": 0},
        {"messages": [says(words(" "))]},
        {"messages": [says(words("x"), role="assistant")]},
        {"tool_choice": {"type": "any"}, "tools": TOOLS},
        {"unknown": 1},
    ],
)
def test_what_the_messages_api_refuses(claude: Ask, change: dict[str, Any]) -> None:
    body = {"messages": [says(words("Hello"))], **change}
    refused = claude(body.pop("messages"), **body)
    assert refused.status_code == 400
    assert refused.json()["error"]["type"] == "invalid_request_error"


def test_the_stream_of_the_messages_api(claude: Ask) -> None:
    answer = claude([says(words("Hello"))], stream=True)
    kinds = [event["type"] for event in events(answer.text)]
    assert kinds[0] == "message_start"
    assert kinds[-2:] == ["message_delta", "message_stop"]


def test_gemini_wants_its_signature() -> None:
    call = {"id": "c1", "type": "function", "function": {"name": "search", "arguments": "{}"}}
    messages = [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "c1", "content": "x"},
    ]
    with running(google.Google().app()) as url:
        path = f"{url}/v1beta/openai/chat/completions"
        headers = {"Authorization": f"Bearer {google.KEY}"}
        body = {"model": google.MODEL, "messages": messages}
        refused = httpx2.post(path, json=body, headers=headers, trust_env=False)
        assert "thought_signature" in refused.json()[0]["error"]["message"]
        call["extra_content"] = {"google": {"thought_signature": google.STAND_IN}}
        assert httpx2.post(path, json=body, headers=headers, trust_env=False).status_code == 200


def test_azure_filters_and_knows_only_what_is_deployed() -> None:
    with running(azure.Azure().app()) as url:

        def ask(model: str, text: str) -> httpx2.Response:
            body = {"model": model, "messages": [{"role": "user", "content": text}]}
            path = f"{url}/openai/v1/chat/completions"
            return httpx2.post(path, json=body, headers={"api-key": azure.KEY}, trust_env=False)

        assert ask(azure.DEPLOYMENT, "Hello").status_code == 200
        blocked = ask(azure.DEPLOYMENT, azure.FORBIDDEN).json()["error"]
        assert blocked["code"] == "content_filter"
        assert ask("gpt-sold-one", "Hello").json()["error"]["code"] == "DeploymentNotFound"


def test_bedrock_refuses_what_is_not_signed() -> None:
    with running(bedrock.Bedrock().app()) as url:
        assert httpx2.get(f"{url}/v1/models", trust_env=False).status_code == 401
        headers = {"Authorization": f"Bearer {bedrock.API_KEY}"}
        assert httpx2.get(f"{url}/v1/models", headers=headers, trust_env=False).is_success


def test_tokens_end() -> None:
    now = [0.0]
    server = tokens.TokenServer(lifetime=60, now=lambda: now[0])
    with running(server.app()) as login, running(Company(server).app()) as url:
        form = {
            "client_id": tokens.CLIENT,
            "client_secret": tokens.SECRET,
            "scope": f"{tokens.AUDIENCE}/.default",
        }
        address = f"{login}/{tokens.TENANT}/oauth2/v2.0/token"
        answer = httpx2.post(address, data=form, trust_env=False).json()
        headers = {"Authorization": f"Bearer {answer['access_token']}"}
        assert httpx2.get(f"{url}/v1/models", headers=headers, trust_env=False).is_success
        now[0] = 61
        assert httpx2.get(f"{url}/v1/models", headers=headers, trust_env=False).status_code == 401
        wrong = httpx2.post(address, data=form | {"client_secret": "x"}, trust_env=False).json()
        assert wrong["error_codes"] == [7000215]
