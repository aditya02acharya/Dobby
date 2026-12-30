import httpx2
import pytest

from dobby.core.errors import Invalid
from dobby.gateway import addresses, explanations
from dobby.gateway.addresses import (
    endpoint,
    host_of,
    normalise,
    query_of,
    root_of,
    through_docker_host,
    with_version,
    without_query,
)
from dobby.gateway.discovery import discover, generation_url
from dobby.gateway.explanations import explain
from dobby.gateway.failures import RequestFailed
from dobby.gateway.presets import PRESETS
from dobby.gateway.sign_in.base import KeySignIn
from dobby.gateway.transport import Connection, Outgoing, Transport


@pytest.mark.parametrize(
    ("pasted", "expected"),
    [
        ("https://openrouter.ai", "https://openrouter.ai/api/v1"),
        ("https://openrouter.ai/api/", "https://openrouter.ai/api/v1"),
        ("openrouter.ai/api/v1/chat/completions", "https://openrouter.ai/api/v1"),
        ("https://gateway.example", "https://gateway.example/v1"),
        (" https://Gateway.example/v1/ ", "https://gateway.example/v1"),
        ("https://gateway.example/v1/models#y", "https://gateway.example/v1"),
        ("https://gateway.example/v1/models?x=1#y", "https://gateway.example/v1?x=1"),
        (
            "https://res.openai.azure.com/openai/deployments/gpt/chat/completions?api-version=2026-10-01",
            "https://res.openai.azure.com/openai/deployments/gpt?api-version=2026-10-01",
        ),
        ("gateway.example?api-version=1", "https://gateway.example/v1?api-version=1"),
        ("https://gateway.example/v1/responses", "https://gateway.example/v1"),
        ("https://gateway.example/llm", "https://gateway.example/llm"),
        ("localhost:11434", "http://localhost:11434/v1"),
        ("192.168.1.5:1234/v1", "http://192.168.1.5:1234/v1"),
        ("litellm:4000", "http://litellm:4000/v1"),
        ("http://[::1]:8000", "http://[::1]:8000/v1"),
        ("api.groq.com", "https://api.groq.com/openai/v1"),
    ],
)
def test_addresses_are_understood_in_any_form(pasted: str, expected: str) -> None:
    assert normalise(pasted) == expected
    assert normalise(expected) == expected


@pytest.mark.parametrize(
    "pasted",
    [
        "",
        "ftp://x.example",
        "https://",
        "not an address",
        "[::1",
        "x.example:port",
        "a/b c",
        "https://me:pw@x.example",
        "https://x.example/v1?api-key=abc",
        "https://x.example/v1?a=1&Access_Token=abc",
    ],
)
def test_what_is_no_address_is_refused(pasted: str) -> None:
    with pytest.raises(Invalid):
        normalise(pasted)


def test_a_query_stays_with_every_part_of_the_api() -> None:
    base = "https://gateway.example/openai?api-version=2026-10-01&x="
    assert (
        endpoint(base, "/models")
        == "https://gateway.example/openai/models?api-version=2026-10-01&x="
    )
    assert query_of(base) == {"api-version": "2026-10-01", "x": ""}
    assert without_query(base) == "https://gateway.example/openai"
    assert with_version(base) == "https://gateway.example/openai/v1?api-version=2026-10-01&x="
    assert with_version("https://gateway.example/v1?a=1") is None
    assert root_of("https://gateway.example/v1?a=1") == "https://gateway.example"
    assert (
        through_docker_host("http://localhost:1/v1?a=1") == "http://host.docker.internal:1/v1?a=1"
    )
    assert endpoint("http://localhost:1/v1", "/models") == "http://localhost:1/v1/models"


async def test_the_query_of_an_address_is_sent_with_every_request() -> None:
    seen: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        return httpx2.Response(200, json={"data": [], "choices": []})

    transport = Transport(httpx2.AsyncClient(transport=httpx2.MockTransport(respond)))
    base = normalise("https://gateway.example/openai/v1/chat/completions?api-version=2026-10-01")
    connection = Connection(
        "gtw_1", "Azure", PRESETS["custom"], base, KeySignIn("key"), {}, False, False
    )
    await discover(transport, connection)
    outgoing = Outgoing(
        "chat", "https://gateway.example/openai/v1/chat/completions", {"model": "m"}
    )
    async with transport.post(connection, outgoing) as reply:
        assert [chunk async for chunk in reply.chunks] == [{"data": [], "choices": []}]
    assert generation_url(connection, "gen 1").endswith(
        "/generation?api-version=2026-10-01&id=gen%201"
    )
    await transport.close()
    assert seen == [
        "https://gateway.example/openai/v1/models?api-version=2026-10-01",
        "https://gateway.example/openai/v1/chat/completions?api-version=2026-10-01",
    ]


def test_parts_of_an_address() -> None:
    assert host_of("http://Localhost:1234/v1") == "localhost:1234"
    assert root_of("http://localhost:1234/v1") == "http://localhost:1234"
    assert through_docker_host("http://127.0.0.1:1234/v1") == "http://host.docker.internal:1234/v1"


@pytest.mark.parametrize("inside", [True, False])
def test_localhost_in_a_container_gets_the_right_advice(
    monkeypatch: pytest.MonkeyPatch, inside: bool
) -> None:
    monkeypatch.setattr(addresses, "in_container", lambda: inside)
    monkeypatch.setattr(explanations, "in_container", lambda: inside)
    refused = RequestFailed("ConnectError", unreachable=True)
    error = explain(refused, gateway="Ollama", base_url="http://localhost:11434/v1")
    assert ("http://host.docker.internal:11434/v1" in str(error)) is inside
    other = explain(refused, gateway="Ollama", base_url="http://ollama:11434/v1")
    assert "host.docker.internal" not in str(other)
    suggested = addresses.for_this_machine("http://localhost:1234/v1")
    assert ("host.docker.internal" in suggested) is inside
