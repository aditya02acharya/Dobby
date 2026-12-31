"""Which hosts may be contacted.

Text on a web page can make the agent open any URL, and Dobby sits inside somebody's network. So
an address is used only when it belongs to the public internet, however it is written and whatever
name leads to it.
"""

import asyncio
import re
import socket
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address, ip_network
from urllib.parse import urlsplit

import idna

type Address = IPv4Address | IPv6Address
type Resolve = Callable[[str, int], Awaitable[list[Address]]]

_LABEL = re.compile(r"[a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?")
_NUMBER = re.compile(r"[0-9]+|0x[0-9a-f]*")

# Inside these, the last four bytes (or the ones given) are the IPv4 address really reached.
_TRANSLATED = [
    (ip_network("::ffff:0:0/96"), 0),  # IPv4-mapped
    (ip_network("::/96"), 0),  # IPv4-compatible, long abandoned
    (ip_network("64:ff9b::/96"), 0),  # NAT64
    (ip_network("2002::/16"), 80),  # 6to4: directly after the prefix
]
# All IPv6 addresses handed out for the internet. What lies outside, such as the old site-local
# fec0::/10, may lead anywhere, though Python calls most of it global.
_IPV6_INTERNET = ip_network("2000::/3")
# Where clouds answer their own machines, with credentials among other things, besides the
# link-local 169.254.169.254: Azure, Alibaba, Oracle, and AWS and Google by IPv6.
_CLOUD_CONTROL = frozenset(
    map(
        ip_address,
        ("168.63.129.16", "100.100.100.200", "192.0.0.192", "fd00:ec2::254", "fd20:ce::254"),
    )
)
# Names that mean "here" or "inside", for when a proxy resolves names in our place. So does every
# name without a dot.
_INSIDE_ENDINGS = (".localhost", ".local", ".internal", ".intranet", ".lan", ".home.arpa")
_LOWEST_FREE_PORT = 1024
_WEB_PORTS = frozenset({80, 443})


class AddressRefused(Exception):
    """The address must not be contacted."""


class BadAddress(AddressRefused):
    """It is not an address that Dobby can open at all."""


class NameNotFound(Exception):
    """DNS does not know the name, or could not be asked."""


@dataclass(frozen=True)
class Target:
    """The part of a URL that says whom to contact, in one canonical form."""

    scheme: str
    host: str  # lower case, ASCII, without a final dot; IPv6 without brackets
    port: int

    @property
    def address(self) -> Address | None:
        try:
            return ip_address(self.host)
        except ValueError:
            return None


def read_target(url: str) -> Target:
    """Everything that is compared or connected to later uses this one reading of the URL."""
    if any(character.isspace() or not character.isprintable() for character in url):
        raise BadAddress("The address contains a space or an invisible character.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as error:
        raise BadAddress("That is not a valid web address.") from error
    if parts.scheme not in {"http", "https"}:
        raise BadAddress("Only http and https addresses can be opened.")
    if parts.username is not None or "\\" in url:
        raise BadAddress("Addresses with a user name, password or backslash are not opened.")
    if not parts.hostname:
        raise BadAddress("The address has no host name.")
    return Target(
        parts.scheme,
        _canonical_host(parts.hostname),
        port or (443 if parts.scheme == "https" else 80),
    )


def _canonical_host(host: str) -> str:
    if ":" in host:
        try:
            address = IPv6Address(host)
        except ValueError as error:
            raise BadAddress("That is not a valid IPv6 address.") from error
        if address.scope_id:
            raise AddressRefused("Addresses on the local network cannot be opened.")
        return str(address)
    try:
        # Also turns look-alikes of dots and digits into plain ones.
        name = (
            idna.encode(host.removesuffix("."), uts46=True).decode() if not host.isascii() else host
        )
    except idna.IDNAError as error:
        raise BadAddress(f"{host!r} is not a valid host name.") from error
    name = name.lower().removesuffix(".")
    labels = name.split(".")
    if len(name) > 253 or not all(_LABEL.fullmatch(label) for label in labels):
        raise BadAddress(f"{host!r} is not a valid host name.")
    if _NUMBER.fullmatch(labels[-1]):  # systems read 127.1, 0x7f.0.0.1 and 2130706433 as addresses
        try:
            return str(IPv4Address(name))
        except ValueError as error:
            raise BadAddress("Write an IP address as four plain numbers.") from error
    return name


def is_public(address: Address) -> bool:
    if isinstance(address, IPv6Address):
        inner = _ipv4_inside(address)
        if inner is not None:
            return is_public(inner)
        if address not in _IPV6_INTERNET:
            return False
    return address.is_global and not address.is_multicast and not hands_out_credentials(address)


def _ipv4_inside(address: IPv6Address) -> IPv4Address | None:
    for network, shift in _TRANSLATED:
        if isinstance(network, IPv6Network) and address in network:
            return IPv4Address((int(address) >> shift) & 0xFFFFFFFF)
    return None


def _really_reached(address: Address) -> Address:
    """The IPv4 address that an IPv6 one stands for, or the address itself."""
    return (_ipv4_inside(address) if isinstance(address, IPv6Address) else None) or address


def hands_out_credentials(address: Address) -> bool:
    """Every link-local address counts. Nothing that anybody wants to open is at one."""
    reached = _really_reached(address)
    return reached.is_link_local or reached in _CLOUD_CONTROL


@dataclass(frozen=True)
class PrivateHosts:
    """Hosts inside the network that the administrator has named, such as a company wiki.

    `wiki` or `wiki:8080` names one host. `.corp.example` names every host below that domain.
    """

    entries: frozenset[str]

    @classmethod
    def read(cls, entries: Iterable[str]) -> PrivateHosts:
        return cls(frozenset(entry.strip().lower() for entry in entries if entry.strip()))

    def include(self, target: Target) -> bool:
        host = f"[{target.host}]" if ":" in target.host else target.host
        if target.host in self.entries or f"{host}:{target.port}" in self.entries:
            return True
        return any(entry.startswith(".") and target.host.endswith(entry) for entry in self.entries)


def check_port(target: Target) -> None:
    """Keeps mail servers and the like from being addressed by way of a URL."""
    if target.port not in _WEB_PORTS and target.port < _LOWEST_FREE_PORT:
        raise AddressRefused(f"Port {target.port} is not used for web pages.")


def check_name(target: Target) -> None:
    """What can be said without DNS."""
    address = target.address
    if address is not None:
        check_addresses(target, [address])
    elif "." not in target.host or target.host.endswith(_INSIDE_ENDINGS):
        raise AddressRefused(_inside(target))


def check_addresses(target: Target, addresses: Sequence[Address]) -> None:
    """One private address among several is enough to refuse: which one is used is chance."""
    check_credentials(target, addresses)
    if not all(is_public(address) for address in addresses):
        raise AddressRefused(_inside(target))


def check_credentials(target: Target, addresses: Sequence[Address]) -> None:
    """Holds even for a host that the administrator has named."""
    if any(hands_out_credentials(address) for address in addresses):
        raise AddressRefused(
            f"{target.host} is a link-local address or one where a cloud hands out credentials, "
            "which is never opened."
        )


def _inside(target: Target) -> str:
    return (
        f"{target.host} is inside a private network, which web pages must not lead to. An "
        "administrator can allow it by name in DOBBY_ALLOWED_PRIVATE_HOSTS."
    )


async def resolve(host: str, port: int) -> list[Address]:
    """Every address of `host`, IPv4 first because many container networks have no IPv6."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise NameNotFound(host) from error
    addresses = dict.fromkeys(ip_address(entry[4][0]) for entry in found)
    return sorted(addresses, key=lambda address: address.version)
