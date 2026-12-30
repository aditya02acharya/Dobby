"""Gateway addresses as people paste them."""

import ipaddress
import re
import socket
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from dobby.core.errors import Invalid
from dobby.sources.addresses import is_link_local, really_reached

DOCKER_HOST = "host.docker.internal"

_ENDPOINTS = (
    "/chat/completions", "/completions", "/responses", "/embeddings", "/models", "/messages",
)  # fmt: skip
_HOST = re.compile(r"[\w.-]+|[0-9a-f:.]+(%\w+)?")  # a name, or an IPv6 address
# Where the machines of a cloud get their credentials, besides the link-local 169.254.169.254.
_CREDENTIAL_HOSTS = frozenset({
    "metadata", "metadata.google.internal", "metadata.goog", "metadata.azure.internal",
    "instance-data", "instance-data.ec2.internal", "168.63.129.16", "100.100.100.200",
    "192.0.0.192", "fd00:ec2::254", "fd20:ce::254",
})  # fmt: skip
_SECRET = ("key", "token", "secret", "password", "signature")
_KNOWN = {  # where the API lives on hosts whose front page people paste
    "openrouter.ai": "/api/v1",
    "api.groq.com": "/openai/v1",
    "generativelanguage.googleapis.com": "/v1beta/openai",
    "api.fireworks.ai": "/inference/v1",
    "api.deepseek.com": "",
}


def normalise(pasted: str) -> str:
    """The base address: a scheme, no endpoint, no slash at the end, and `/v1` if no path is given.

    A query stays, because some gateways need one with every request, such as `?api-version=`.

    Raises Invalid for something that is not a web address, or where no gateway may be.
    """
    text = pasted.strip()
    try:
        if "://" not in text:
            text = f"{'http' if is_nearby(text) else 'https'}://{text}"
        parts = urlsplit(text)
        host, _ = parts.hostname, parts.port
    except ValueError as error:
        raise Invalid(f'"{pasted}" is not a web address: {error}.') from error
    is_web = parts.scheme in ("http", "https") and bool(host) and " " not in text
    if not is_web or not _HOST.fullmatch(host or ""):
        raise Invalid(f'"{pasted}" is not a web address. It should look like https://host/v1.')
    if _hands_out_credentials(host or ""):
        raise Invalid(
            f'"{host}" is a link-local address or one where a cloud hands out credentials, and no '
            "gateway answers there. Use the gateway's own address."
        )
    if parts.username or parts.password:
        raise Invalid("Leave the user name and password out of the address. Use the key instead.")
    if any(word in name.lower() for name in query_of(text) for word in _SECRET):
        raise Invalid(
            "Take the key out of the address and put it in the key field: an address is visible to "
            "everyone who is signed in."
        )
    path = parts.path.rstrip("/")
    for endpoint in _ENDPOINTS:
        path = path.removesuffix(endpoint)
    usual = _KNOWN.get(host, "/v1")
    if path in ("", "/v1") or (path and usual.startswith(f"{path}/")):
        path = usual
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def endpoint(base_url: str, path: str) -> str:
    """The address of one part of the API, such as `/models`, with the query the gateway needs."""
    parts = urlsplit(base_url)
    return urlunsplit(parts._replace(path=f"{parts.path}{path}"))


def without_query(base_url: str) -> str:
    return urlunsplit(urlsplit(base_url)._replace(query=""))


def query_of(base_url: str) -> dict[str, str]:
    """What is sent with every request."""
    return dict(parse_qsl(urlsplit(base_url).query, keep_blank_values=True))


def with_version(base_url: str) -> str | None:
    """The same address with `/v1`, to try when nothing answers without it."""
    return None if urlsplit(base_url).path.endswith("/v1") else endpoint(base_url, "/v1")


def host_of(base_url: str) -> str:
    """Host and port. A key that is stored for one is never sent to another."""
    return urlsplit(base_url).netloc.lower()


def root_of(base_url: str) -> str:
    """Where a server's own API starts, beside its OpenAI-compatible one."""
    return without_query(base_url).removesuffix("/v1")


def at_path(base_url: str, path: str) -> str:
    """Another place on the same host."""
    return urlunsplit(urlsplit(base_url)._replace(path=path))


def is_loopback(base_url: str) -> bool:
    return _is_loopback_host(urlsplit(base_url).hostname or "")


def for_this_machine(base_url: str) -> str:
    """The address to use for a server on the person's computer, also from inside a container."""
    if not (is_loopback(base_url) and in_container()):
        return base_url
    return through_docker_host(base_url)


def through_docker_host(base_url: str) -> str:
    parts = urlsplit(base_url)
    port = f":{parts.port}" if parts.port else ""
    return urlunsplit((parts.scheme, f"{DOCKER_HOST}{port}", parts.path, parts.query, ""))


def in_container() -> bool:
    return Path("/.dockerenv").exists() or Path("/run/.containerenv").exists()


def is_nearby(address: str) -> bool:
    """Whether an address without a scheme is on this machine or network, where TLS is rare."""
    host = urlsplit(f"//{address}").hostname or ""
    if _is_loopback_host(host) or host == DOCKER_HOST or (host and "." not in host):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host.endswith(".local")


def _hands_out_credentials(host: str) -> bool:
    """However it is written: systems read 0xa9fea9fe and 2852039166 as 169.254.169.254, and may
    take other forms of a letter or digit for the plain one."""
    name = unicodedata.normalize("NFKC", host).lower().rstrip(".")
    try:
        address = ipaddress.ip_address(name if ":" in name else socket.inet_aton(name))
    except ValueError, OSError:
        return name in _CREDENTIAL_HOSTS
    return is_link_local(address) or str(really_reached(address)) in _CREDENTIAL_HOSTS


def _is_loopback_host(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified
