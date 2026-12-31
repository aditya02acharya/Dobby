"""Runs one of our modules in a child process with hard limits on time and memory.

For parsers of files that people hand over or that programs made: Python cannot stop a thread, and
memory that a parser takes is taken from the whole service. The child has an empty environment,
above all without our keys and passwords, and cannot write files. Its side is `limited_child`.
"""

import asyncio
import json
import logging
import sys
import tempfile

log = logging.getLogger(__name__)

_MEGABYTE = 1024 * 1024


class LimitedProcess:
    def __init__(
        self,
        *,
        seconds: int = 60,
        memory_bytes: int = 1536 * _MEGABYTE,
        at_once: int = 2,
        longest_answer: int = 64 * _MEGABYTE,
    ) -> None:
        self._seconds = seconds
        self._memory_bytes = memory_bytes
        self._longest_answer = longest_answer
        self._turns = asyncio.Semaphore(at_once)

    async def run(self, module: str, request: bytes) -> bytes | None:
        """What `python -m module` answers to `request`, or None when it did not manage to."""
        limits = {"seconds": self._seconds, "memory_bytes": self._memory_bytes}
        async with self._turns:
            return await self._run(module, json.dumps(limits).encode() + b"\n" + request)

    async def _run(self, module: str, request: bytes) -> bytes | None:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-m",
            module,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={"PYTHONWARNINGS": "ignore"},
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
            log.info("%s: %s", module, complaints[-500:].decode("utf-8", "replace"))
        too_long = len(answer) > self._longest_answer
        return None if process.returncode != 0 or too_long else answer
