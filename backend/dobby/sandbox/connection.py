"""The connection to the sandbox service: the token, long waits, and errors in plain words."""

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, BinaryIO

import httpx2
from pydantic import ValidationError

from .errors import (
    CouldNotProcess,
    SandboxFileMissing,
    SandboxRefused,
    SandboxTooLarge,
    SandboxUnavailable,
)
from .models import Answer

_MEGABYTE = 1024 * 1024
_QUEUE_SECONDS = 900  # runs wait for a free slot, and each of those ahead may take minutes
_CONNECT_SECONDS = 5
_TRANSFER_SECONDS = 120

_REFUSALS: dict[int, type[SandboxRefused]] = {
    404: SandboxFileMissing,
    413: SandboxTooLarge,
}


def _opened(path: Path) -> BinaryIO:
    return path.open("rb")


class Pieces:
    """A file on this machine as the body of a request, from its beginning each time it is sent."""

    def __init__(self, path: Path) -> None:
        self._path = path

    async def __aiter__(self) -> AsyncIterator[bytes]:
        with await asyncio.to_thread(_opened, self._path) as file:
            while piece := await asyncio.to_thread(file.read, _MEGABYTE):
                yield piece


class Connection:
    """`read_token` is asked again when a token is refused: the service writes it when it starts."""

    def __init__(
        self,
        url: str,
        read_token: Callable[[], str | None],
        transport: httpx2.AsyncBaseTransport | None,
    ) -> None:
        self._read_token = read_token
        self._token: str | None = None
        self._client = httpx2.AsyncClient(
            base_url=url,
            transport=transport,
            trust_env=False,  # a neighbour, never reached through the company's proxy
            timeout=httpx2.Timeout(_TRANSFER_SECONDS, connect=_CONNECT_SECONDS),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def work[T: Answer](
        self, url: str, body: dict[str, Any], seconds: float, answer: type[T]
    ) -> T:
        """A request that is answered when the work is done."""
        longest = seconds + _QUEUE_SECONDS
        response = await self.send(
            "POST", url, json=body, timeout=httpx2.Timeout(longest, connect=_CONNECT_SECONDS)
        )
        return read(response, answer)

    async def download(self, url: str, name: str, max_bytes: int) -> bytes:
        request = self._client.build_request("GET", url)
        response = await self._authorised(request, stream=True)
        try:
            await _raise_for_error(response)
            received = bytearray()
            async for chunk in response.aiter_bytes():
                received += chunk
                if len(received) > max_bytes:
                    raise SandboxTooLarge(
                        f"{name} is larger than {max_bytes / _MEGABYTE:.0f} MB, so it was "
                        "not read. Make it smaller or split it."
                    )
        except httpx2.HTTPError as error:
            raise _unreachable(error) from error
        finally:
            await response.aclose()
        return bytes(received)

    async def send(self, method: str, url: str, **options: Any) -> httpx2.Response:
        response = await self._authorised(self._client.build_request(method, url, **options))
        await _raise_for_error(response)
        return response

    async def _authorised(
        self, request: httpx2.Request, *, stream: bool = False
    ) -> httpx2.Response:
        """Send with the token, reading it again once if the service does not accept it."""
        fresh = self._token is None
        if fresh:
            await self._renew_token()
        response = await self._attempt(request, stream=stream)
        if response.status_code != httpx2.codes.UNAUTHORIZED or fresh:
            return response
        await response.aclose()
        await self._renew_token()
        return await self._attempt(request, stream=stream)

    async def _renew_token(self) -> None:
        try:
            self._token = await asyncio.to_thread(self._read_token)
        except OSError as error:
            raise SandboxUnavailable(
                "The file with the sandbox's token could not be read. Check its permissions."
            ) from error

    async def _attempt(self, request: httpx2.Request, *, stream: bool) -> httpx2.Response:
        request.headers["Authorization"] = f"Bearer {self._token or ''}"
        try:
            return await self._client.send(request, stream=stream)
        except httpx2.HTTPError as error:
            raise _unreachable(error) from error


def read[T: Answer](response: httpx2.Response, answer: type[T]) -> T:
    try:
        return answer.model_validate_json(response.content)
    except ValidationError as error:
        raise SandboxUnavailable(
            "The sandbox answered in a way this version does not understand. "
            "Update both images to the same version."
        ) from error


async def _raise_for_error(response: httpx2.Response) -> None:
    if response.is_success:
        return
    await response.aread()
    code, message, detail = _error_body(response)
    status = response.status_code
    if status == httpx2.codes.UNAUTHORIZED:
        raise SandboxUnavailable(
            "The sandbox did not accept Dobby's token. Check that both use the same token file, "
            "then restart them."
        )
    if status >= 500:
        raise SandboxUnavailable(message)
    kind = CouldNotProcess if code == CouldNotProcess.code else _REFUSALS.get(status)
    raise (kind or SandboxRefused)(message, reason=code, **detail)


def _error_body(response: httpx2.Response) -> tuple[str, str, dict[str, Any]]:
    try:
        error = response.json()["error"]
        detail = {key: value for key, value in error.get("detail", {}).items() if key != "reason"}
        return str(error["code"]), str(error["message"]), detail
    except ValueError, KeyError, TypeError, AttributeError:
        return "unknown", f"The sandbox answered with status {response.status_code}.", {}


def _unreachable(error: httpx2.HTTPError) -> SandboxUnavailable:
    if isinstance(error, httpx2.ReadTimeout):
        return SandboxUnavailable("The sandbox took too long to answer. It may be overloaded.")
    return SandboxUnavailable(
        "The sandbox could not be reached. Check that its container is running."
    )
