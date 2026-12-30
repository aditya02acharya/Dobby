"""Keeps the start and the end of a stream. Errors are usually at one of the two."""

import asyncio
from dataclasses import dataclass


@dataclass(frozen=True)
class Captured:
    text: str
    truncated: bool


async def capture(stream: asyncio.StreamReader, limit: int) -> Captured:
    """Read to the end, however much there is, holding at most `limit` bytes in memory."""
    head = bytearray()
    tail = bytearray()
    dropped = 0
    half = limit // 2
    while chunk := await stream.read(65536):
        room = half - len(head)
        head += chunk[:room]
        tail += chunk[room:]
        if (excess := len(tail) - half) > 0:
            del tail[:excess]
            dropped += excess
    if not dropped:
        return Captured((head + tail).decode(errors="replace"), truncated=False)
    middle = f"\n[... {dropped} bytes left out ...]\n"
    text = head.decode(errors="replace") + middle + tail.decode(errors="replace")
    return Captured(text, truncated=True)
