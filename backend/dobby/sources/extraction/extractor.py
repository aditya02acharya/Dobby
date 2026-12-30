"""Runs the parsers in a child process. The package's docstring says why."""

import asyncio
import json
import logging
import sys
import tempfile
from datetime import timedelta
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from pydantic import ValidationError

from dobby.core.clock import Clock
from dobby.sources.fetched import Fetched

from .document import Extracted

log = logging.getLogger(__name__)

_MEGABYTE = 1024 * 1024
_CHILD = ("-I", "-m", "dobby.sources.extraction.child")
_LONGEST_ANSWER = 64 * _MEGABYTE
_AT_ONCE = 2


class Extractor:
    """Never raises because of what is in a file."""

    def __init__(
        self, clock: Clock, *, seconds: int = 60, memory_bytes: int = 1536 * _MEGABYTE
    ) -> None:
        self._clock = clock
        self._seconds = seconds
        self._memory_bytes = memory_bytes
        self._turns = asyncio.Semaphore(_AT_ONCE)

    async def extract(
        self, data: bytes, *, name: str = "", media_type: str = "", charset: str = "", url: str = ""
    ) -> Extracted:
        """`url` is where a page came from, which its links are relative to."""
        settings = {
            "seconds": self._seconds,
            "memory_bytes": self._memory_bytes,
            "given": {"name": name, "media_type": media_type, "charset": charset, "url": url},
        }
        async with self._turns:
            answer = await self._run(json.dumps(settings).encode() + b"\n" + data)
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

    async def _run(self, request: bytes) -> bytes | None:
        """The child's answer, or None when it did not manage to give one."""
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            *_CHILD,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={"PYTHONWARNINGS": "ignore"},  # above all without our keys and passwords
            cwd=tempfile.gettempdir(),
        )
        try:
            async with asyncio.timeout(self._seconds * 1.5):  # processor time has its own limit
                answer, complaints = await process.communicate(request)
        except TimeoutError:
            return None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if complaints:
            log.info("Extraction: %s", complaints[-500:].decode("utf-8", "replace"))
        too_long = len(answer) > _LONGEST_ANSWER
        return None if process.returncode != 0 or too_long else answer
