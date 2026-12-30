"""Runs the parsers in a child process. The package's docstring says why."""

import json
import logging
from datetime import timedelta
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from pydantic import ValidationError

from dobby.contract import Peek
from dobby.core.clock import Clock
from dobby.core.limited import LimitedProcess
from dobby.sources.fetched import Fetched

from .document import Extracted

log = logging.getLogger(__name__)

_MEGABYTE = 1024 * 1024
_CHILD = "dobby.sources.extraction.child"
_PEEKING = "dobby.sources.extraction.peeking"


class Extractor:
    """Never raises because of what is in a file."""

    def __init__(
        self, clock: Clock, *, seconds: int = 60, memory_bytes: int = 1536 * _MEGABYTE
    ) -> None:
        self._clock = clock
        self._process = LimitedProcess(seconds=seconds, memory_bytes=memory_bytes)

    async def extract(
        self, data: bytes, *, name: str = "", media_type: str = "", charset: str = "", url: str = ""
    ) -> Extracted:
        """`url` is where a page came from, which its links are relative to."""
        about = {"name": name, "media_type": media_type, "charset": charset, "url": url}
        return await self._read(json.dumps(about).encode() + b"\n" + data)

    async def extract_stored(self, path: Path, name: str) -> Extracted:
        """A file that a person handed over, with what looks like a secret in it. The child reads
        it from the disk, so its size does not count here."""
        return await self._read(_named(path, name))

    async def peek(self, path: Path, name: str) -> Peek:
        """The beginning of a stored file, as it is shown to a person."""
        answer = await self._process.run(_PEEKING, _named(path, name))
        try:
            return Peek.model_validate_json(answer or "")
        except ValidationError:
            return Peek(kind="nothing")

    async def _read(self, request: bytes) -> Extracted:
        answer = await self._process.run(_CHILD, request)
        if answer is None:
            return Extracted.unreadable("This file takes too much time or memory to read.")
        try:
            extracted = Extracted.model_validate_json(answer)
        except ValidationError:
            log.exception("The extraction process gave an answer that makes no sense")
            return Extracted.unreadable("This file could not be read.")
        published = extracted.published_at
        if published and published > self._clock.now() + timedelta(days=1):
            return extracted.model_copy(update={"published_at": None})  # a mistake, or a plan
        return extracted

    async def extract_fetched(self, fetched: Fetched) -> Extracted:
        """What an address on the web led to."""
        return await self.extract(
            fetched.data,
            name=PurePosixPath(unquote(urlsplit(fetched.final_url).path)).name,
            media_type=fetched.media_type,
            charset=fetched.charset,
            url=fetched.final_url,
        )


def _named(path: Path, name: str) -> bytes:
    return json.dumps({"path": str(path.absolute()), "name": name}).encode() + b"\n"
