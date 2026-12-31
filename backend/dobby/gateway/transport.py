"""Sending requests. The OpenAI package carries them; everything it would decide itself is off."""

import json
import re
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, override

import httpx2
import openai
from openai import AsyncOpenAI, AsyncStream
from openai._streaming import ServerSentEvent

from dobby import __version__
from dobby.core.addresses import AddressRefused, NameNotFound
from dobby.core.answers import CompressedAnswer, limited

from .addresses import query_of, without_query
from .failures import (
    RequestFailed,
    compressed,
    from_body,
    from_response,
    from_sdk,
    not_an_answer,
    not_contacted,
    redirected,
)
from .preset import Preset
from .sign_in.base import SignIn

# Between two signs of life. Some providers are silent while a model thinks.
_TIMEOUT = openai.Timeout(connect=15.0, read=300.0, write=60.0, pool=60.0)
_LOOKUP_SECONDS = 20.0
_LARGEST_ANSWER = 20 * 1024 * 1024  # bytes: lists of models, and answers in one piece
_LARGEST_STREAM = 100 * 1024 * 1024  # a stream sends hundreds of bytes for each token

_STREAM = re.compile(r"\s*(data|event|id|retry)?:")
_DATA = re.compile(r"^data:(.*)$", re.MULTILINE)
_DONE = "[DONE]"


@dataclass(frozen=True)
class Connection:
    """A gateway, ready to be called."""

    id: str
    name: str
    preset: Preset
    base_url: str
    sign_in: SignIn = field(repr=False)
    headers: dict[str, str]
    no_training: bool
    zero_retention: bool
    status: str = "untested"
    secret_headers: dict[str, str] = field(default_factory=dict, repr=False)

    def secrets(self) -> tuple[str, ...]:
        """What must be taken out of everything the gateway says."""
        return (*self.sign_in.secrets(), *self.secret_headers.values())

    def all_headers(self) -> dict[str, str]:
        return {**dict(self.preset.headers), **self.headers, **self.secret_headers}


@dataclass(frozen=True)
class Outgoing:
    """A request to a model, written in full."""

    wire: str
    url: str  # whole, without the query that this gateway wants with everything
    body: dict[str, Any]
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Ending:
    announced: bool = False  # the gateway closed its stream with [DONE]


@dataclass(frozen=True)
class Reply:
    headers: Mapping[str, str]
    chunks: AsyncIterator[dict[str, Any]]
    ending: Ending  # known once `chunks` has been read to its end


class _Stream(AsyncStream[object]):
    """Remembers the closing [DONE], which the package swallows.

    Some gateways send nothing else to say that an answer is finished.
    """

    said_done = False

    async def _iter_events(self) -> AsyncIterator[ServerSentEvent]:
        async for event in super()._iter_events():
            self.said_done = self.said_done or event.data.startswith(_DONE)
            yield event


class _Client(AsyncOpenAI):
    """Leaves signing in to us."""

    def __init__(self, sign_with: httpx2.Auth, **settings: Any) -> None:
        super().__init__(api_key="none", **settings)  # it insists on a key, which is never sent
        self._sign_with = sign_with

    @property
    @override
    def custom_auth(self) -> httpx2.Auth:
        return self._sign_with


class Transport:
    def __init__(self, carrier: httpx2.AsyncBaseTransport) -> None:
        """`carrier` keeps requests away from where clouds hand out credentials, whatever a name
        leads to at the time: see `sources.setup.build_connection_transport`."""
        # Redirects are not followed: a key goes to the host it was entered for and no other.
        self._http = httpx2.AsyncClient(
            transport=carrier,
            timeout=_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
            event_hooks=limited(_most_of),
        )

    @asynccontextmanager
    async def post(self, connection: Connection, outgoing: Outgoing) -> AsyncGenerator[Reply]:
        """The answer in pieces, or in one piece from gateways that do not stream.

        Leaving the block closes the connection, which tells the provider to stop. Every problem
        is raised as RequestFailed.
        """
        stream = await _signed_in(connection, lambda auth: self._open(connection, outgoing, auth))
        try:
            ending = Ending()
            yield Reply(stream.response.headers, _chunks(stream, ending), ending)
        finally:
            await stream.close()

    async def get(
        self, connection: Connection, url: str, question: dict[str, Any] | None = None
    ) -> Any:
        """A JSON document of the gateway, at a full address. A question is sent as a POST."""
        headers = {**connection.all_headers(), "User-Agent": _USER_AGENT}
        return await _signed_in(
            connection, lambda auth: self._lookup(url, headers, question, auth=auth)
        )

    async def get_public(self, url: str, *, seconds: float = _LOOKUP_SECONDS) -> Any:
        """A JSON document that anyone may read. Nothing about the person is sent."""
        return await self._lookup(url, {"User-Agent": _USER_AGENT}, seconds=seconds)

    async def close(self) -> None:
        await self._http.aclose()

    async def _lookup(
        self,
        url: str,
        headers: dict[str, str],
        question: dict[str, Any] | None = None,
        *,
        seconds: float = _LOOKUP_SECONDS,
        auth: httpx2.Auth | None = None,
    ) -> Any:
        method = "GET" if question is None else "POST"
        try:
            response = await self._http.request(
                method, url, headers=headers, json=question, timeout=seconds, auth=auth
            )
        except CompressedAnswer as error:
            raise compressed(error) from error
        except httpx2.TransportError as error:
            raise RequestFailed(f"{type(error).__name__}: {error}", unreachable=True) from error
        except (AddressRefused, NameNotFound) as error:
            raise not_contacted(error) from error
        except httpx2.InvalidURL as error:
            raise RequestFailed(f"The address is not valid: {error}") from error
        if response.is_redirect:
            raise redirected(response)
        if response.is_error:
            raise from_response(response)
        try:
            return response.json()
        except ValueError as error:
            raise not_an_answer(response.text) from error

    async def _open(self, connection: Connection, outgoing: Outgoing, auth: httpx2.Auth) -> _Stream:
        client = _Client(
            auth,
            base_url=without_query(connection.base_url),
            default_query=query_of(connection.base_url),
            max_retries=0,  # a hidden retry would be money the budget does not know about
            http_client=self._http,
            timeout=_TIMEOUT,
            default_headers={
                **connection.all_headers(),
                **outgoing.headers,
                "User-Agent": _USER_AGENT,
            },
        )
        try:
            return await client.post(
                outgoing.url,
                cast_to=object,
                body=outgoing.body,
                stream=True,
                stream_cls=_Stream,
            )
        except (AddressRefused, NameNotFound) as error:
            raise not_contacted(error) from error
        except openai.APIError as error:
            # Its own words hold the whole answer, in which a gateway may repeat the key.
            raise from_sdk(error, started=False) from None


_USER_AGENT = f"Dobby/{__version__}"


def _most_of(response: httpx2.Response) -> int:
    return _LARGEST_STREAM if _is_stream(response) else _LARGEST_ANSWER


def _is_stream(response: httpx2.Response) -> bool:
    return "text/event-stream" in response.headers.get("content-type", "")


async def _signed_in[T](connection: Connection, ask: Callable[[httpx2.Auth], Awaitable[T]]) -> T:
    """Ask, and once more with a new token when the gateway did not know the first."""
    auth = await connection.sign_in.ready()
    try:
        return await ask(auth)
    except RequestFailed as failure:
        newer = await connection.sign_in.renewed(auth) if failure.status == 401 else None
        if newer is None:
            raise
    return await ask(newer)


async def _chunks(stream: _Stream, ending: Ending) -> AsyncIterator[dict[str, Any]]:
    response = stream.response
    started = False
    if not _is_stream(response):
        for chunk in await _read_whole(response, ending):
            yield chunk
        return
    try:
        async for chunk in stream:
            started = True
            if isinstance(chunk, dict):
                yield chunk
        ending.announced = stream.said_done
    except openai.APIError as error:
        raise from_sdk(error, started=started) from None
    except ValueError as error:  # a line that is not JSON
        raise RequestFailed(f"The stream is damaged: {error}", started=True) from error


async def _read_whole(response: httpx2.Response, ending: Ending) -> list[dict[str, Any]]:
    """An answer in one piece, or a stream that its gateway forgot to announce."""
    try:
        text = (await response.aread()).decode("utf-8", "replace")
    except httpx2.TransportError as error:
        raise RequestFailed(f"{type(error).__name__}: {error}", started=True) from error
    lines = _DATA.findall(text) if _STREAM.match(text) else [text]
    ending.announced = any(line.strip() == _DONE for line in lines)
    try:
        chunks = [json.loads(line) for line in lines if line.strip() != _DONE]
    except (ValueError, RecursionError) as error:
        raise not_an_answer(text) from error
    for chunk in chunks:
        if not isinstance(chunk, dict):
            raise not_an_answer(text)
        if chunk.get("error"):
            raise from_body(chunk["error"], started=len(chunks) > 1)
    return chunks
