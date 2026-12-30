import json
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx2
import pytest
from conftest import OPEN, SEARCH, TOOLS, Client, chat, chat_tool, events

from mock_gateway.relay.cli import NOTHING_WAITING, main
from mock_gateway.relay.store import RelayStore
from mock_gateway.settings import Settings
from mock_gateway.testing import running_gateway

Relay = Callable[..., tuple[int, str, str]]


@pytest.fixture
def relay(relay_dir: Path, capsys: pytest.CaptureFixture[str]) -> Relay:
    def run(*arguments: str) -> tuple[int, str, str]:
        capsys.readouterr()
        status = main(["--dir", str(relay_dir), *arguments])
        return status, *capsys.readouterr()

    return run


@pytest.fixture
def ask(client: Client):
    """Send a chat request in the background, as a client that is waiting for its model."""
    with ThreadPoolExecutor(4) as pool:
        yield lambda body: pool.submit(client.chat, body)


def number(page: str) -> str:
    return page.split()[2]


def log(relay_dir: Path, model: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (relay_dir / model / "log.jsonl").open()]


def test_text_answer_is_priced_and_logged(relay: Relay, ask, relay_dir: Path) -> None:
    waiting: Future[httpx2.Response] = ask(chat("relay/text", "What is 2 + 2?"))
    _, page, _ = relay("next", "--model", "relay/text", "--wait", "5")
    assert "What is 2 + 2?" in page
    assert relay("answer", number(page), "--text", "4")[0] == 0
    body = waiting.result(5).json()
    assert body["choices"][0]["message"]["content"] == "4"
    assert body["usage"]["cost"] > 0
    [entry] = log(relay_dir, "text")
    assert entry["status"] == "answered"
    assert entry["body"]["messages"][0]["content"] == "What is 2 + 2?"
    assert entry["answer"]["text"] == "4"
    assert float(entry["usage"]["cost_usd"]) == pytest.approx(body["usage"]["cost"])
    assert relay("next", "--model", "text")[0] == NOTHING_WAITING


def test_streams_stay_alive_while_waiting(client: Client, relay: Relay, ask) -> None:
    waiting = ask(chat("relay/stream", stream=True))
    page = relay("next", "--model", "stream", "--wait", "5")[1]
    time.sleep(0.8)
    relay("answer", number(page), "--tool", "search", "{}", "--strictness", "off")
    text = waiting.result(5).text
    assert text.count(": MOCK GATEWAY PROCESSING") >= 3
    assert events(text)[-1] == "[DONE]"


def test_next_turn_shows_only_what_is_new(relay: Relay, ask) -> None:
    system = {"role": "system", "content": "You are the lead. " + "Rules. " * 40}
    clauses = "\n".join(f"Clause {i}: cite every figure in section {i}." for i in range(9))
    pinned = clauses + "\nMoney left: ${}\nTime left: 2 hours"
    first = {"role": "user", "content": pinned.format("5.00")}
    body = {"model": "relay/lead", "messages": [system, first], "tools": TOOLS}
    waiting = ask(body)
    page = relay("next", "--model", "lead", "--wait", "5")[1]
    assert "Rules." in page and '"query"' in page
    call = ("--tool", "search", '{"query": "buses"}', "--tool", "open", '{"url": "http://x"}')
    assert relay("answer", number(page), *call)[0] == 0
    message = waiting.result(5).json()["choices"][0]["message"]

    results = [
        {"role": "tool", "tool_call_id": c["id"], "content": f"Result of {c['function']['name']}"}
        for c in message["tool_calls"]
    ]
    edited = {"role": "user", "content": pinned.format("4.90")}
    follow_up = {**body, "messages": [system, edited, message, *results]}
    waiting = ask({**follow_up, "parallel_tool_calls": False})
    turn = relay("next", "--model", "lead", "--wait", "5")[1]
    assert f"Continues #{number(page)}" in turn
    assert "Rules." not in turn and '"query"' not in turn
    assert "At most one tool call per turn." in turn
    assert "+Money left: $4.90" in turn and "Clause 3" not in turn
    assert "your last answer" in turn and "Result of search" in turn and "Result of open" in turn
    assert "Rules." in relay("next", "--model", "lead", "--full")[1]
    relay("answer", number(turn), "--text", "Done")
    waiting.result(5)

    other = ask({**body, "messages": [system, {"role": "user", "content": "A different job"}]})
    page = relay("next", "--model", "lead", "--wait", "5")[1]
    assert "Continues" not in page and "Rules." in page
    relay("answer", number(page), "--text", "ok")
    other.result(5)


def test_invalid_answers_are_refused_until_fixed(relay: Relay, ask) -> None:
    strict = {**SEARCH, "properties": {"query": {"type": "string"}}, "additionalProperties": False}
    tools = [chat_tool("search", strict, strict=True), chat_tool("open", OPEN)]
    waiting = ask(chat("relay/checked", tools=tools, parallel_tool_calls=False))
    n = number(relay("next", "--model", "checked", "--wait", "5")[1])

    def refused(*arguments: str) -> str:
        status, _, errors = relay("answer", n, *arguments)
        assert status == 1
        return errors

    assert "No tool named 'delete'" in refused("--tool", "delete", "{}")
    assert "not valid JSON" in refused("--tool", "search", "{oops")
    assert "'query' is a required property" in refused("--tool", "search", "{}")
    assert "one call at a time" in refused("--tool", "open", "{}", "--tool", "open", "{}")
    assert "empty" in refused()
    # Not a strict tool: real models make this mistake, so it is sent with a warning.
    status, _, errors = relay("answer", n, "--tool", "open", "{}")
    assert status == 0
    assert "Warning: open: $: 'url' is a required property" in errors
    assert waiting.result(5).json()["choices"][0]["finish_reason"] == "tool_calls"
    assert "already answered" in relay("answer", n, "--text", "again")[2]


def test_json_answer_is_checked_against_the_schema(relay: Relay, ask, tmp_path: Path) -> None:
    schema = {
        "type": "object",
        "properties": {"title": {"type": "string"}},
        "required": ["title"],
        "additionalProperties": False,
    }
    described = {"name": "brief", "strict": True, "schema": schema}
    wanted = {"type": "json_schema", "json_schema": described}
    waiting = ask(chat("relay/json", response_format=wanted))
    page = relay("next", "--model", "json", "--wait", "5")[1]
    assert "`brief` (strict)" in page
    reply = tmp_path / "reply.json"
    reply.write_text('{"name": "x"}')
    assert relay("answer", number(page), "--json", str(reply))[0] == 1
    reply.write_text('{"title": "x"}')
    assert relay("answer", number(page), "--json", str(reply))[0] == 0
    assert waiting.result(5).json()["choices"][0]["message"]["content"] == '{"title": "x"}'


def test_request_is_withdrawn_when_the_client_leaves(
    client: Client, relay: Relay, relay_dir: Path
) -> None:
    for stream in (True, False):
        body = chat("relay/gone", f"stream {stream}", stream=stream)
        with client.http.stream("POST", "/v1/chat/completions", json=body):
            page = relay("next", "--model", "gone", "--wait", "5")[1]
        deadline = time.monotonic() + 5
        while RelayStore(relay_dir).waiting(["gone"]) and time.monotonic() < deadline:
            time.sleep(0.05)
        status, _, errors = relay("answer", number(page), "--text", "too late")
        assert status == 1
        assert "the client stopped waiting" in errors
    assert [entry["status"] for entry in log(relay_dir, "gone")] == ["cancelled", "cancelled"]


def test_answer_must_fit_the_output_limit(relay: Relay, ask) -> None:
    """The gateway would cut it, and the player would never know."""
    waiting = ask(chat("relay/short", max_tokens=3))
    n = number(relay("next", "--model", "short", "--wait", "5")[1])
    status, _, errors = relay("answer", n, "--text", "Far more than three tokens")
    assert status == 1
    assert "the request allows 3" in errors
    assert relay("answer", n, "--text", "Far more than three tokens", "--finish", "length")[0] == 0
    choice = waiting.result(5).json()["choices"][0]
    assert (choice["message"]["content"], choice["finish_reason"]) == ("Far more tha", "length")


def test_filtered_answer_on_responses(client: Client, relay: Relay) -> None:
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(client.responses, {"model": "relay/filtered", "input": "x"})
        n = number(relay("next", "--model", "filtered", "--wait", "5")[1])
        assert relay("answer", n, "--finish", "content_filter")[0] == 0
        body = waiting.result(5).json()
    assert body["status"] == "incomplete"
    assert body["incomplete_details"] == {"reason": "content_filter"}


def test_gateway_stops_while_a_request_is_waiting(tmp_path: Path) -> None:
    with ThreadPoolExecutor(1) as pool:
        with running_gateway(Settings(relay_dir=tmp_path, relay_keepalive=0.1)) as url:
            waiting = pool.submit(Client(url).chat, chat("relay/stuck"))
            assert main(["--dir", str(tmp_path), "next", "--wait", "5"]) == 0
            stopping = time.monotonic()
        with pytest.raises(httpx2.RemoteProtocolError):
            waiting.result(5)
    assert time.monotonic() - stopping < 4
    assert [entry["status"] for entry in log(tmp_path, "stuck")] == ["cancelled"]


def test_timeout_is_reported_inside_the_response(tmp_path: Path) -> None:
    settings = Settings(relay_dir=tmp_path, relay_timeout=0.3)
    with running_gateway(settings) as url:
        client = Client(url)
        assert client.chat(chat("relay/late")).json()["error"]["code"] == 504
        assert client.chunks(chat("relay/late"))[-1]["error"]["code"] == 504
        body = {"model": "relay/late", "input": "x", "stream": True}
        assert events(client.responses(body).text)[-1]["type"] == "error"
    assert [entry["status"] for entry in log(tmp_path, "late")] == ["expired"] * 3


def test_workers_serve_different_models_at_the_same_time(client: Client, relay_dir: Path) -> None:
    """Three workers, three models, five requests each; every answer reaches its own caller."""
    store = RelayStore(relay_dir)
    models = ["worker-a", "worker-b", "worker-c"]

    def work(model: str) -> None:
        for _ in range(5):
            while not (waiting := store.waiting([model])):
                time.sleep(0.02)
            question = waiting[0].request.last_user
            assert (
                main(["--dir", str(relay_dir), "answer", str(waiting[0].n), "--text", question])
                == 0
            )
            while store.find(waiting[0].n):
                time.sleep(0.02)

    workers = [threading.Thread(target=work, args=(model,)) for model in models]
    for worker in workers:
        worker.start()
    questions = [(model, f"{model} question {i}") for model in models for i in range(5)]
    with ThreadPoolExecutor(15) as pool:
        replies = list(
            pool.map(lambda q: client.chat(chat(f"relay/{q[0]}", q[1])).json(), questions)
        )
    for worker in workers:
        worker.join(10)
    texts = [reply["choices"][0]["message"]["content"] for reply in replies]
    assert texts == [question for _, question in questions]
