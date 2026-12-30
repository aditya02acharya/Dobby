"""Who is really contacted, whatever a name says."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from ipaddress import ip_address

import httpx2
import pytest
from pydantic import SecretStr

from dobby.sources.addresses import Address, AddressRefused, NameNotFound, PrivateHosts
from dobby.sources.setup import build_transport
from dobby.sources.transport import GuardedTransport, Proxies

NOBODY = PrivateHosts.read([])


def dns(answers: dict[str, list[str]]) -> Callable:
    """A resolver whose successive answers for a name may differ."""
    remaining = {name: list(given) for name, given in answers.items()}

    async def resolve(host: str, port: int) -> list[Address]:
        if not remaining.get(host):
            raise NameNotFound(host)
        given = remaining[host].pop(0) if len(remaining[host]) > 1 else remaining[host][0]
        return [ip_address(address) for address in given.split()]

    return resolve


@asynccontextmanager
async def client(transport: GuardedTransport) -> AsyncGenerator[httpx2.AsyncClient]:
    async with httpx2.AsyncClient(transport=transport, trust_env=False, timeout=2) as client:
        yield client


@pytest.mark.parametrize(
    "address",
    ["10.0.0.5", "127.0.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.5", "8.8.8.8 10.0.0.5"],
)
async def test_a_name_that_leads_inside_is_refused(address: str):
    transport = GuardedTransport(NOBODY, resolver=dns({"innocent.example": [address]}))
    async with client(transport) as http:
        with pytest.raises(AddressRefused, match=r"private network|link-local"):
            await http.get("http://innocent.example/")


async def test_a_name_is_looked_up_once_and_that_answer_is_used(monkeypatch):
    """Otherwise the second answer could lead inside after the first one was approved."""
    contacted = []

    async def connect(self, request: httpx2.Request) -> httpx2.Response:
        contacted.append((request.url.host, request.headers["Host"], request.extensions))
        return httpx2.Response(200)

    monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", connect)
    resolver = dns({"rebinding.example": ["93.184.215.14", "127.0.0.1"]})
    async with client(GuardedTransport(NOBODY, resolver=resolver)) as http:
        await http.get("https://rebinding.example/")
        with pytest.raises(AddressRefused):  # the next request is checked anew
            await http.get("https://rebinding.example/")
    [(address, host, extensions)] = contacted
    assert (address, host) == ("93.184.215.14", "rebinding.example")
    assert extensions["sni_hostname"] == "rebinding.example"  # the certificate must match the name


async def test_a_named_private_host_is_reached_but_never_a_metadata_service(site):
    site.html("/", "<p>wiki</p>")
    answers = dns({"wiki": ["127.0.0.1"], "cloud": ["169.254.169.254"]})
    hosts = PrivateHosts.read(["wiki", "cloud"])
    async with client(GuardedTransport(hosts, resolver=answers)) as http:
        assert (await http.get(f"http://wiki:{site.port}/")).text == "<p>wiki</p>"
        assert site.requests[-1].headers["host"] == f"wiki:{site.port}"
        with pytest.raises(AddressRefused, match="link-local"):
            await http.get("http://cloud/")


async def test_another_address_of_the_host_is_tried_when_one_does_not_answer(site):
    site.html("/", "here")
    transport = GuardedTransport(
        PrivateHosts.read(["wiki"]), resolver=dns({"wiki": ["127.0.0.9 127.0.0.1"]})
    )
    async with client(transport) as http:
        assert (await http.get(f"http://wiki:{site.port}/")).text == "here"


@asynccontextmanager
async def proxy() -> AsyncGenerator[tuple[str, list[str]]]:
    """Notes the first line of every request and answers a plain one itself."""
    lines: list[str] = []

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        lines.append((await reader.readline()).decode().strip())
        while (await reader.readline()).strip():
            pass
        refused = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n"
        plain = b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nvia proxy"
        writer.write(refused if lines[-1].startswith("CONNECT") else plain)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    async with server:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}", lines


async def test_behind_a_proxy_the_name_is_passed_on_even_if_only_the_proxy_knows_it():
    async with proxy() as (url, lines):
        transport = GuardedTransport(NOBODY, Proxies(https=url, http=url), dns({}))
        async with client(transport) as http:
            assert (await http.get("http://outside.example/a")).text == "via proxy"
            with pytest.raises(httpx2.ProxyError):
                await http.get("https://outside.example/a")
    assert lines == [
        "GET http://outside.example/a HTTP/1.1",
        "CONNECT outside.example:443 HTTP/1.1",
    ]


async def test_a_proxy_may_be_given_without_its_scheme(settings, site):
    settings = settings.model_copy(update={"http_proxy": SecretStr("127.0.0.1:1")})
    async with client(build_transport(settings)) as http:
        with pytest.raises(httpx2.ConnectError):
            await http.get("http://8.8.8.8/")


async def test_a_proxy_is_not_asked_for_what_is_known_to_be_inside():
    answers = dns({"intranet.example": ["10.0.0.5"]})
    async with proxy() as (url, lines):
        transport = GuardedTransport(NOBODY, Proxies(https=url, http=url), answers)
        async with client(transport) as http:
            for host in ("intranet.example", "10.0.0.5", "169.254.169.254", "db", "[::1]"):
                with pytest.raises(AddressRefused):
                    await http.get(f"http://{host}/")
    assert lines == []


async def test_exceptions_to_the_proxy_are_contacted_directly_with_every_check(site):
    site.html("/", "direct")
    async with proxy() as (url, lines):
        proxies = Proxies(http=url, exceptions="other.example, .corp.example,127.0.0.0/8")
        answers = dns({"wiki.corp.example": ["127.0.0.1"], "outside.example": ["8.8.8.8"]})
        async with client(GuardedTransport(NOBODY, proxies, answers)) as http:
            for host in ("wiki.corp.example", "127.0.0.1"):
                with pytest.raises(AddressRefused):
                    await http.get(f"http://{host}:{site.port}/")
            assert (await http.get("http://outside.example/")).text == "via proxy"
        # A private host that was named is never sent to the proxy, which could not reach it.
        named = GuardedTransport(PrivateHosts.read(["wiki"]), proxies, dns({"wiki": ["127.0.0.1"]}))
        async with client(named) as http:
            assert (await http.get(f"http://wiki:{site.port}/")).text == "direct"
    assert lines == ["GET http://outside.example/ HTTP/1.1"]


async def test_a_connected_server_may_be_inside_but_never_where_clouds_keep_credentials(site):
    """`inside_too`, for the servers an owner connected by address."""
    site.html("/", "inside")
    lookup = dns({"wiki.corp": ["127.0.0.1"], "turns.example": ["127.0.0.1", "169.254.169.254"]})
    async with client(GuardedTransport(NOBODY, resolver=lookup, inside_too=True)) as http:
        assert (await http.get(f"http://wiki.corp:{site.port}/")).text == "inside"
        assert (await http.get(f"http://turns.example:{site.port}/")).text == "inside"
        for inside in (
            f"http://turns.example:{site.port}/",
            "http://169.254.169.254/",
            "http://[fe80::1]/",
            "http://168.63.129.16/",
            "http://100.100.100.200/",
            "http://[::ffff:100.100.100.200]/",
        ):
            with pytest.raises(AddressRefused, match="link-local"):
                await http.get(inside)
    assert len(site.requests) == 2


async def test_a_connected_server_behind_a_proxy_is_checked_as_far_as_can_be_known():
    lookup = dns({"metadata.example": ["169.254.169.254"]})
    async with proxy() as (url, lines):
        transport = GuardedTransport(NOBODY, Proxies(http=url), lookup, inside_too=True)
        async with client(transport) as http:
            assert (await http.get("http://only-the-proxy-knows.example/")).text == "via proxy"
            assert (await http.get("http://wiki/")).text == "via proxy"
            for inside in ("http://metadata.example/", "http://169.254.169.254/"):
                with pytest.raises(AddressRefused, match="link-local"):
                    await http.get(inside)
    assert lines == [
        "GET http://only-the-proxy-knows.example/ HTTP/1.1",
        "GET http://wiki/ HTTP/1.1",
    ]
