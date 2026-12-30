"""Keeps other websites away from a service that listens on the person's own machine.

A page on any website can send requests to localhost. Two checks stop it:
- `Host` must be a name we expect. After DNS rebinding it is still the attacker's name.
- A request that changes something must come from our own page, going by `Origin`.
"""

from collections.abc import Iterable
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from .errors import error_response

_THIS_MACHINE = frozenset({"localhost", "127.0.0.1", "[::1]"})
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class SameOriginOnly:
    def __init__(self, app: ASGIApp, allowed_hosts: Iterable[str]) -> None:
        self._app = app
        self._hosts = _THIS_MACHINE | {_name(host) for host in allowed_hosts}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if _name(host) not in self._hosts:
            response = error_response(
                421,
                "unexpected_host",
                f'Dobby does not answer to "{host}". Open it by one of its own names, or add this '
                "one to DOBBY_ALLOWED_HOSTS.",
            )
            await response(scope, receive, send)
        elif scope["method"] not in _SAFE_METHODS and not _from_our_page(headers, host):
            response = error_response(
                403,
                "cross_origin",
                "This request came from another website, so it was refused.",
            )
            await response(scope, receive, send)
        else:
            await self._app(scope, receive, send)


def _name(host: str) -> str:
    """The host without its port. IPv6 addresses keep their brackets."""
    name, _, port = host.rpartition(":")
    return (name if name and port.isdigit() else host).lower()


def _from_our_page(headers: Headers, host: str) -> bool:
    origin = headers.get("origin")
    if origin is not None:
        return urlsplit(origin).netloc.lower() == host.lower()
    # Browsers always send at least one of these headers. Programs such as curl send neither.
    return headers.get("sec-fetch-site", "none") in {"same-origin", "none"}
