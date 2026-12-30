import asyncio
from ipaddress import ip_address

import httpx2
import pytest

from dobby.contract import GatewayWrite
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
from dobby.gateway.errors import GatewayAddressRefused
from dobby.gateway.explanations import explain
from dobby.gateway.failures import RequestFailed
from dobby.gateway.presets import PRESETS
from dobby.gateway.sign_in.base import KeySignIn
from dobby.gateway.transport import Connection, Outgoing, Transport
from dobby.services import Services
from dobby.sources.addresses import Address, NameNotFound, PrivateHosts
from dobby.sources.transport import GuardedTransport
from dobby.store.tables import JobRow

from .scripted import scripted_gateway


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


@pytest.mark.parametrize(
    "pasted",
    [
        "http://169.254.169.254/v1",
        "169.254.170.2",
        "http://2852039166/latest",
        "http://0xa9.0xfe.0xa9.0xfe",
        "http://[fe80::1]:8000/v1",
        "http://[::ffff:169.254.169.254]/v1",
        "http://metadata.google.internal./v1",
        "METADATA.google.internal",
        "http://[fd00:ec2::254]",
        "http://168.63.129.16",
        "http://[::ffff:168.63.129.16]",
        "http://[::ffff:6464:64c8]",
        "http://\uff11\uff16\uff19.254.169.254/v1",
    ],
)
def test_where_clouds_hand_out_credentials_is_no_gateway(pasted: str) -> None:
    with pytest.raises(Invalid, match="link-local"):
        normalise(pasted)


@pytest.mark.parametrize("host", ["127.0.0.1", "10.1.2.3", "172.17.0.1", "[fd12::1]", "nas.local"])
def test_models_in_the_own_network_stay_reachable(host: str) -> None:
    assert normalise(f"http://{host}:11434") == f"http://{host}:11434/v1"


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

    transport = Transport(httpx2.MockTransport(respond))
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


@pytest.mark.parametrize("inside", ["169.254.169.254", "168.63.129.16", "100.100.100.200"])
async def test_a_name_that_later_leads_to_where_clouds_keep_credentials_is_not_asked(
    services: Services, job: JobRow, mock_url: str, inside: str
) -> None:
    """The address is read when it is entered. The name can answer differently afterwards."""
    answers = [ip_address("127.0.0.1")]
    asked: list[str] = []

    async def lookup(host: str, _: int) -> list[Address]:
        asked.append(host)
        return answers

    guard = GuardedTransport(PrivateHosts.read([]), resolver=lookup, inside_too=True)
    gateway = await scripted_gateway(services, job.id, carrier=guard, url=named(mock_url))
    connected = await gateway.gateways.refresh(gateway.model_ref.partition("/")[0])
    assert connected.status == "ok", connected.status_detail
    assert set(asked) == {"models.example"}

    answers[:] = [ip_address("127.0.0.1"), ip_address(inside)]
    asked.clear()
    with pytest.raises(GatewayAddressRefused, match=r"sent\. models\.example is a link"):
        await gateway.client.complete(gateway.call())
    assert len(asked) == 1, "asking again would change nothing"
    [entry] = await services.budget.entries(job.id)
    assert (entry.settled, entry.actual_usd) == (True, 0)
    refreshed = await gateway.gateways.refresh(connected.id)
    assert refreshed.status == "error"
    assert "where a cloud hands out credentials" in refreshed.status_detail


async def test_a_name_that_nobody_knows_is_a_gateway_that_cannot_be_reached() -> None:
    async def nobody(host: str, _: int) -> list[Address]:
        raise NameNotFound(host)

    transport = Transport(GuardedTransport(PrivateHosts.read([]), resolver=nobody, inside_too=True))
    with pytest.raises(RequestFailed, match=r"no address is known for models\.example") as failed:
        await transport.get_public("https://models.example/v1/models")
    assert failed.value.unreachable
    await transport.close()


async def test_dobby_s_own_gateways_have_this_guard(
    services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def lookup(*_: object, **__: object) -> list[tuple]:
        return [(0, 0, 0, "", ("100.100.100.200", 80))]

    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Elsewhere", base_url="http://models.example/v1")
    gateway = await services.gateways.add(write, owner)
    assert "Nothing was sent. models.example is a link-local address" in gateway.status_detail


def named(url: str) -> str:
    return url.replace("127.0.0.1", "models.example").replace("localhost", "models.example")
