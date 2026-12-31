"""How much of another server's answer is taken in, for clients that read answers whole.

Clients unpack a compressed answer by themselves, and 600 KB can then become 600 MB. So these ask
for answers that are not compressed, refuse one that is all the same, and count what arrives.
"""

from collections.abc import AsyncIterator, Callable
from typing import Any, override

import httpx2


class CompressedAnswer(httpx2.RemoteProtocolError):
    """Its status and headers can be read all the same."""

    def __init__(self, response: httpx2.Response) -> None:
        super().__init__("The answer is compressed, which was not asked for.")
        self.status, self.headers = response.status_code, response.headers


def sent_compressed(who: str) -> str:
    """What that means, for whoever runs `who` or can ask them."""
    return (
        f"{who} compresses its answers although Dobby asks for them uncompressed, so they cannot "
        "be read. Whoever runs it has to turn compression off for this address, there or in a "
        "proxy in front of it."
    )


async def ask_uncompressed(request: httpx2.Request) -> None:
    """A hook for requests."""
    request.headers["Accept-Encoding"] = "identity"


def keep_below(
    response: httpx2.Response, most: int, *, refused: Callable[[], None] = lambda: None
) -> None:
    """For a hook for responses. A larger answer ends in a `RemoteProtocolError`; `refused` is told
    of it first, for clients whose library hides that error."""
    if response.headers.get("Content-Encoding", "").strip().lower() not in ("", "identity"):
        refused()
        raise CompressedAnswer(response)
    response.stream = _Counted(response.stream, most, refused)


def limited(most: Callable[[httpx2.Response], int]) -> dict[str, list[Callable[..., Any]]]:
    """The hooks of a client that takes no more than `most` bytes of an answer."""

    async def keep(response: httpx2.Response) -> None:
        keep_below(response, most(response))

    return {"request": [ask_uncompressed], "response": [keep]}


class _Counted(httpx2.AsyncByteStream):
    def __init__(self, stream: Any, most: int, refused: Callable[[], None]) -> None:
        self._stream = stream
        self._most = most
        self._refused = refused

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        size = 0
        async for chunk in self._stream:
            size += len(chunk)
            if size > self._most:
                self._refused()
                raise httpx2.RemoteProtocolError("The answer is too large.")
            yield chunk

    @override
    async def aclose(self) -> None:
        await self._stream.aclose()
