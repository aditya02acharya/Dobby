"""Sending requests. The OpenAI package carries them; everything it would decide itself is off."""

import json
import re
from collections.abc import AsyncGenerator, AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx2
import openai
from openai import AsyncOpenAI, AsyncStream
from openai._streaming import ServerSentEvent

from dobby import __version__

from .addresses import query_of, without_query
from .failures import RequestFailed, from_body, from_response, from_sdk, not_an_answer
from .presets import Preset

# Between two signs of life. Some providers are silent while a model thinks.
_TIMEOUT = openai.Timeout(connect=15.0, read=300.0, write=60.0, pool=60.0)
_LOOKUP_SECONDS = 20.0
_LIMITS = httpx2.Limits(max_connections=200, max_keepalive_connections=20)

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
    key: str | None = field(repr=False)
    headers: dict[str, str]
    no_training: bool
    zero_retention: bool
    status: str = "untested"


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


class Transport:
    def __init__(self, http: httpx2.AsyncClient | None = None) -> None:
        self._http = http or openai.DefaultAsyncHttpx2Client(timeout=_TIMEOUT, limits=_LIMITS)

    @asynccontextmanager
    async def post(
        self, connection: Connection, path: str, body: dict[str, Any]
    ) -> AsyncGenerator[Reply]:
        """The answer in pieces, or in one piece from gateways that do not stream.

        Leaving the block closes the connection, which tells the provider to stop. Every problem
        is raised as RequestFailed.
        """
        try:
            stream = await self._sdk(connection).post(
                path, cast_to=object, body=body, stream=True, stream_cls=_Stream
            )
        except openai.APIError as error:
            raise from_sdk(error, started=False) from error
        try:
            ending = Ending()
            yield Reply(stream.response.headers, _chunks(stream, ending), ending)
        finally:
            await stream.close()

    async def get(
        self, connection: Connection, url: str, question: dict[str, Any] | None = None
    ) -> Any:
        """A JSON document of the gateway, at a full address. A question is sent as a POST."""
        headers = {"User-Agent": _USER_AGENT, **connection.headers}
        if connection.key:
            headers["Authorization"] = f"Bearer {connection.key}"
        return await self._lookup(url, headers, question)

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
    ) -> Any:
        method = "GET" if question is None else "POST"
        try:
            response = await self._http.request(
                method, url, headers=headers, json=question, timeout=seconds
            )
        except httpx2.TransportError as error:
            raise RequestFailed(f"{type(error).__name__}: {error}", unreachable=True) from error
        except httpx2.InvalidURL as error:
            raise RequestFailed(f"The address is not valid: {error}") from error
        if response.is_error:
            raise from_response(response)
        try:
            return response.json()
        except ValueError as error:
            raise not_an_answer(response.text) from error

    def _sdk(self, connection: Connection) -> AsyncOpenAI:
        return AsyncOpenAI(
            base_url=without_query(connection.base_url),
            default_query=query_of(connection.base_url),
            # The package insists on a key. Local servers ignore it.
            api_key=connection.key or "none",
            max_retries=0,  # a hidden retry would be money the budget does not know about
            http_client=self._http,
            timeout=_TIMEOUT,
            default_headers={**connection.headers, "User-Agent": _USER_AGENT},
        )


_USER_AGENT = f"Dobby/{__version__}"


async def _chunks(stream: _Stream, ending: Ending) -> AsyncIterator[dict[str, Any]]:
    response = stream.response
    started = False
    if "text/event-stream" not in response.headers.get("content-type", ""):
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
        raise from_sdk(error, started=started) from error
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
