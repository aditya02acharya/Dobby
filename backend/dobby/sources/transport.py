"""An HTTP transport that cannot be led into a private network.

It resolves a name once, checks every address and connects to one of those same addresses, so a
name that changes its answer in between gains nothing. It serves one request at a time and follows
no redirects: whoever follows them sends each one through here again. It can be given to any
`httpx2.AsyncClient`, so that other code that calls addresses people typed in is as safe.

**Behind a company proxy** (`HTTPS_PROXY`) the proxy looks names up and connects, and it decides
by name, so pinning an address is not possible. What remains is done: literal addresses and names
that mean "inside" are refused, and so is a name that our own DNS says is private. A name only the
proxy can look up is passed on, and the proxy's rules are then what keeps private hosts apart.
Hosts in `NO_PROXY` are contacted directly, with every check.
"""

from dataclasses import dataclass
from ipaddress import ip_network
from typing import override

import httpx2

from dobby.core.addresses import (
    Address,
    NameNotFound,
    PrivateHosts,
    Resolve,
    Target,
    check_addresses,
    check_credentials,
    check_name,
    check_port,
    read_target,
    resolve,
)

_MOST_ADDRESSES = 3  # tried in turn, before giving up on a host


@dataclass(frozen=True)
class Proxies:
    https: str | None = None
    http: str | None = None
    exceptions: str = ""  # NO_PROXY: "localhost,10.0.0.0/8,.corp.example"

    def choose(self, target: Target) -> str | None:
        proxy = self.https if target.scheme == "https" else self.http
        return None if proxy is None or self._is_exception(target) else proxy

    def _is_exception(self, target: Target) -> bool:
        address = target.address
        for entry in (entry.strip().lower() for entry in self.exceptions.split(",")):
            if entry == "*" or (entry and _names(entry, target, address)):
                return True
        return False


def _names(entry: str, target: Target, address: Address | None) -> bool:
    if address is not None:
        try:
            return address in ip_network(entry, strict=False)
        except ValueError, TypeError:
            return False
    domain = entry.removeprefix("*").removeprefix(".")
    return target.host == domain or target.host.endswith(f".{domain}")


class GuardedTransport(httpx2.AsyncBaseTransport):
    """Raises `AddressRefused` or `NameNotFound` besides the usual errors of `httpx2`."""

    def __init__(
        self,
        private_hosts: PrivateHosts,
        proxies: Proxies | None = None,
        resolver: Resolve = resolve,
        *,
        inside_too: bool = False,
    ) -> None:
        """`inside_too` is for servers that an owner connected, which are often in their own
        network: every host may then be contacted except where clouds hand out credentials, and
        the connection still goes to the very address that was checked."""
        self._private_hosts = private_hosts
        self._inside_too = inside_too
        self._proxies = proxies or Proxies()
        self._resolve = resolver
        # Connections are never reused: requests for two names at one address would share one,
        # though only the first name's certificate was checked.
        self._limits = httpx2.Limits(max_connections=200, max_keepalive_connections=0)
        self._direct = httpx2.AsyncHTTPTransport(limits=self._limits)
        self._proxied: dict[str, httpx2.AsyncHTTPTransport] = {}

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        target = read_target(str(request.url))
        named = self._private_hosts.include(target)
        private = named or self._inside_too
        proxy = None if named else self._proxies.choose(target)
        if not private:
            check_port(target)
        if proxy is not None:
            if not private:
                check_name(target)
            await self._check_if_known(target, private)
            return await self._through(proxy).handle_async_request(
                _addressed_to(request, target.host)
            )
        return await self._connect(request, target, await self._usable_addresses(target, private))

    async def _usable_addresses(self, target: Target, private: bool) -> list[Address]:
        given = target.address
        addresses = [given] if given else await self._resolve(target.host, target.port)
        if not addresses:
            raise NameNotFound(target.host)
        if not private:
            check_addresses(target, addresses)
        else:
            check_credentials(target, addresses)
        return addresses

    async def _check_if_known(self, target: Target, private: bool) -> None:
        check = check_credentials if private else check_addresses
        if target.address is not None:
            check(target, [target.address])
            return
        try:
            check(target, await self._resolve(target.host, target.port))
        except NameNotFound:
            pass  # ordinary behind a proxy: only it knows outside names

    async def _connect(
        self, request: httpx2.Request, target: Target, addresses: list[Address]
    ) -> httpx2.Response:
        """The request goes to an address, while TLS and the `Host` header keep the name."""
        failure: Exception | None = None
        for address in addresses[:_MOST_ADDRESSES]:
            pinned = _addressed_to(request, str(address))
            pinned.extensions["sni_hostname"] = target.host
            try:
                return await self._direct.handle_async_request(pinned)
            except (httpx2.ConnectError, httpx2.ConnectTimeout) as error:
                failure = failure or error  # nothing was sent yet, so the next one may be tried
        raise failure or NameNotFound(target.host)

    def _through(self, proxy: str) -> httpx2.AsyncHTTPTransport:
        if proxy not in self._proxied:
            self._proxied[proxy] = httpx2.AsyncHTTPTransport(proxy=proxy, limits=self._limits)
        return self._proxied[proxy]

    @override
    async def aclose(self) -> None:
        await self._direct.aclose()
        for transport in self._proxied.values():
            await transport.aclose()


def _addressed_to(request: httpx2.Request, host: str) -> httpx2.Request:
    return httpx2.Request(
        request.method,
        request.url.copy_with(host=host),
        headers=request.headers,
        stream=request.stream,
        extensions=dict(request.extensions),
    )
