import pytest

from dobby.core.errors import Invalid
from dobby.gateway import addresses, failures
from dobby.gateway.addresses import host_of, normalise, root_of, through_docker_host
from dobby.gateway.failures import RequestFailed, explain


@pytest.mark.parametrize(
    ("pasted", "expected"),
    [
        ("https://openrouter.ai", "https://openrouter.ai/api/v1"),
        ("https://openrouter.ai/api/", "https://openrouter.ai/api/v1"),
        ("openrouter.ai/api/v1/chat/completions", "https://openrouter.ai/api/v1"),
        ("https://gateway.example", "https://gateway.example/v1"),
        (" https://Gateway.example/v1/ ", "https://gateway.example/v1"),
        ("https://gateway.example/v1/models?x=1#y", "https://gateway.example/v1"),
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
    ],
)
def test_what_is_no_address_is_refused(pasted: str) -> None:
    with pytest.raises(Invalid):
        normalise(pasted)


def test_parts_of_an_address() -> None:
    assert host_of("http://Localhost:1234/v1") == "localhost:1234"
    assert root_of("http://localhost:1234/v1") == "http://localhost:1234"
    assert through_docker_host("http://127.0.0.1:1234/v1") == "http://host.docker.internal:1234/v1"


@pytest.mark.parametrize("inside", [True, False])
def test_localhost_in_a_container_gets_the_right_advice(
    monkeypatch: pytest.MonkeyPatch, inside: bool
) -> None:
    monkeypatch.setattr(addresses, "in_container", lambda: inside)
    monkeypatch.setattr(failures, "in_container", lambda: inside)
    refused = RequestFailed("ConnectError", unreachable=True)
    error = explain(refused, gateway="Ollama", base_url="http://localhost:11434/v1")
    assert ("http://host.docker.internal:11434/v1" in str(error)) is inside
    other = explain(refused, gateway="Ollama", base_url="http://ollama:11434/v1")
    assert "host.docker.internal" not in str(other)
    suggested = addresses.for_this_machine("http://localhost:1234/v1")
    assert ("host.docker.internal" in suggested) is inside
