"""Talking to MCP servers over streamable HTTP. One connection for each request, nothing kept."""

import logging
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx2
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import RequestTimeoutError
from mcp.types import (
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    CallToolResult,
    Implementation,
    InputRequiredResult,
    ListToolsResult,
)
from mcp.types import Tool as ListedTool
from pydantic import ValidationError

from dobby import __version__
from dobby.core.addresses import AddressRefused, NameNotFound, PrivateHosts
from dobby.core.answers import CompressedAnswer, ask_uncompressed, keep_below, sent_compressed
from dobby.core.errors import DobbyError
from dobby.sources.transport import GuardedTransport

from .problems import CallRefused, ConnectionProblem, NoAnswer, SignInRefused, Unreachable

log = logging.getLogger(__name__)

_CONNECT_SECONDS = 15.0
_LARGEST_ANSWER = 10_000_000  # bytes
_MOST_PAGES = 20
_MOST_TOOLS = 500
_GOODBYE_SECONDS = 3.0
_MEDIA_TYPES = frozenset({"application/json", "text/event-stream"})
_NOT_CARRIED_OUT = frozenset({INVALID_PARAMS, INVALID_REQUEST, METHOD_NOT_FOUND})


@dataclass(frozen=True)
class Server:
    name: str
    url: str
    token: str | None


def shown_address(url: str) -> str:
    """Without a query, which can hold a credential."""
    return url.partition("?")[0]


def _any_host() -> httpx2.AsyncBaseTransport:
    return GuardedTransport(PrivateHosts.read([]), inside_too=True)


class McpClient:
    """Every failure is a `ConnectionProblem`, and `NoAnswer` alone leaves an effect in doubt."""

    def __init__(
        self,
        transport: Callable[[], httpx2.AsyncBaseTransport] | None = None,
        *,
        list_seconds: float = 30.0,
        call_seconds: float = 120.0,
    ) -> None:
        """`transport` makes one for each connection. It is what keeps a name that was checked
        when the server was connected from leading somewhere else afterwards."""
        self._transport = transport or _any_host
        self._list_seconds = list_seconds
        self._call_seconds = call_seconds

    @asynccontextmanager
    async def session(self, server: Server) -> AsyncGenerator[Session]:
        """A connection for a few requests in a row."""
        headers = {"User-Agent": f"Dobby/{__version__}"}
        if server.token:
            headers["Authorization"] = f"Bearer {server.token}"
        watch, finished = _Watch(), False
        http = httpx2.AsyncClient(
            transport=self._transport(),
            headers=headers,
            trust_env=False,  # a proxy comes from the settings, with the transport
            timeout=httpx2.Timeout(self._call_seconds, connect=_CONNECT_SECONDS),
            event_hooks={"request": [ask_uncompressed, _hurry_goodbye], "response": [watch.see]},
        )
        try:
            async with http:
                transport = streamable_http_client(
                    server.url,
                    http_client=http,
                    max_sse_event_size=_LARGEST_ANSWER,
                    keep_open_on_network_error=True,  # so that each request reports its own failure
                )
                client = Client(
                    transport,
                    client_info=Implementation(name="Dobby", version=__version__),
                    read_timeout_seconds=self._list_seconds,
                    validate_tool_results=False,
                )
                async with client:
                    yield Session(server, client, watch, self._call_seconds)
                    finished = True
        except* DobbyError as group:  # raised by `Session` or by the caller's own block
            raise _first(group) from None
        except* (
            MCPError,
            httpx2.HTTPError,
            httpx2.InvalidURL,
            OSError,
            ValidationError,
            AddressRefused,
            NameNotFound,
        ) as group:
            # Whatever `Session` did not translate happened while connecting, or while leaving when
            # everything is done. That must not make what was done look like a failure.
            if not finished:
                raise _not_connected(server, watch, _first(group)) from group
            log.info("An MCP server did not end the session well", extra={"server": server.name})


class Session:
    def __init__(self, server: Server, client: Client, watch: _Watch, call_seconds: float) -> None:
        self._server = server
        self._client = client
        self._watch = watch
        self._call_seconds = call_seconds

    async def tools(self) -> list[ListedTool]:
        found: list[ListedTool] = []
        cursor: str | None = None
        for _ in range(_MOST_PAGES):
            page: ListToolsResult = await self._client.list_tools(cursor=cursor)
            found += page.tools
            cursor = page.next_cursor
            if cursor is None or len(found) >= _MOST_TOOLS:
                break
        return found[:_MOST_TOOLS]

    async def call(self, name: str, arguments: dict[str, Any], key: str) -> CallToolResult:
        """Use a tool, once. The server may use `key` to recognise a repeated request."""
        meta: Any = {"dobby/idempotency-key": key} if key else None
        self._watch.forget()
        try:
            result = await self._client.session.call_tool(
                name,
                arguments,
                read_timeout_seconds=self._call_seconds,
                meta=meta,
                allow_input_required=True,
            )
        except MCPError as error:
            raise self._call_problem(error) from error
        except ValidationError as error:
            raise NoAnswer(f"{self._server.name} gave an answer that makes no sense.") from error
        if isinstance(result, InputRequiredResult):
            # Answering for the person would lend their authority to whoever wrote the question.
            raise CallRefused(
                f"{self._server.name} asks for more input before it carries this out, and Dobby "
                "does not answer such questions. Do this step there directly."
            )
        return result

    def _call_problem(self, error: MCPError) -> ConnectionProblem:
        name, status = self._server.name, self._watch.status
        if status is None and _never_sent(error.__cause__):
            return Unreachable(f"{name} could not be reached, so nothing was sent.")
        if isinstance(error, RequestTimeoutError):
            return NoAnswer(f"{name} did not answer within {self._call_seconds:.0f} seconds.")
        if status in {401, 403}:
            return _sign_in_refused(self._server)
        if status is not None and _is_refusal(status):
            why = sent_compressed(name) if self._watch.compressed else error.message[:500]
            return CallRefused(f"{name} refused the request: {why}")
        if self._watch.compressed:
            return NoAnswer(
                f"{sent_compressed(name)} The request itself may have been carried out."
            )
        # The library uses the same codes for answers it cannot read, which say nothing.
        if error.code in _NOT_CARRIED_OUT and self._watch.in_protocol:
            return CallRefused(f"{name} refused the request: {error.message[:500]}")
        return NoAnswer(f"{name} broke off without a result: {error.message[:500]}")


def _is_refusal(status: int) -> bool:
    """307 and 308 ask to send the same request elsewhere. A 303 can follow one that was done."""
    return status in {307, 308} or (400 <= status < 500 and status != 408)


async def _hurry_goodbye(request: httpx2.Request) -> None:
    """Ending the session is a courtesy, and the result is already here."""
    if request.method == "DELETE":
        request.extensions["timeout"] = httpx2.Timeout(_GOODBYE_SECONDS).as_dict()


class _Watch:
    """Sees how the server answered over HTTP, which the MCP library does not pass on."""

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        self.status: int | None = None
        self.in_protocol = False  # it answered in the form that MCP asks for
        self.compressed = False

    async def see(self, response: httpx2.Response) -> None:
        if response.request.method == "POST":  # and not the stream of news, which runs beside it
            media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
            self.status = response.status_code
            self.in_protocol = response.status_code == 200 and media_type in _MEDIA_TYPES
        try:
            keep_below(response, _LARGEST_ANSWER, refused=self.not_in_protocol)
        except CompressedAnswer:
            self.compressed = self.compressed or response.request.method == "POST"
            raise

    def not_in_protocol(self) -> None:
        self.in_protocol = False


def _first(group: BaseExceptionGroup[Any]) -> Exception:
    error: Any = group
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    return error


def _never_sent(cause: BaseException | None) -> bool:
    return isinstance(cause, httpx2.ConnectError | httpx2.ConnectTimeout | httpx2.PoolTimeout)


def _not_connected(server: Server, watch: _Watch, error: Exception) -> ConnectionProblem:
    log.info("Could not use an MCP server", extra={"server": server.name, "cause": repr(error)})
    if watch.status in {401, 403}:
        return _sign_in_refused(server)
    if isinstance(error, AddressRefused):
        return Unreachable(f"{error} Nothing was sent.")
    address = shown_address(server.url)
    if watch.status is None:
        return Unreachable(f"Nothing answered at {address}. Check the address and that it runs.")
    if watch.compressed and watch.status == 200:
        return Unreachable(sent_compressed(server.name))
    return Unreachable(
        f"{address} answered with HTTP {watch.status}, but not as an MCP server does. "
        "Check the address, which often ends in /mcp."
    )


def _sign_in_refused(server: Server) -> SignInRefused:
    said = "does not accept the access token" if server.token else "asks for an access token"
    return SignInRefused(f"{server.name} {said}. Add the connection again with a valid one.")
