"""Talks to the sandbox service.

A job's files there are a working copy: the service removes them after three unused days. The
caller keeps the originals and uploads them again when `list` no longer shows them.
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import httpx2

from .browser_models import BrowseRequest, BrowseResult
from .connection import Connection, Pieces, read
from .errors import SandboxFileMissing, SandboxRefused, SandboxTooLarge, SandboxUnavailable
from .models import (
    CellValue,
    ExecResult,
    FileList,
    Health,
    RecalculateResult,
    RenderResult,
    SandboxFile,
    Unpacked,
)
from .noise import without_noise

_MEGABYTE = 1024 * 1024
LARGEST_UPLOAD = 256 * _MEGABYTE  # unless the service was set up otherwise
LARGEST_DOWNLOAD = 100 * _MEGABYTE
_LONGEST_PATH = 4096  # what Linux accepts


@dataclass(frozen=True)
class SandboxStatus:
    """The sandbox in the words of the system page."""

    ok: bool
    detail: str
    isolation: str = "unknown"  # "container" | "container+landlock" | "unknown"
    isolation_problem: str = ""  # empty when nothing is wrong with it, or nothing is known


class Sandbox:
    """`read_token` is asked again when a token is refused."""

    def __init__(
        self,
        url: str,
        read_token: Callable[[], str | None],
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._connection = Connection(url, read_token, transport)
        self._largest_upload = LARGEST_UPLOAD

    async def close(self) -> None:
        await self._connection.close()

    # --- Files --------------------------------------------------------------

    async def put(self, job_id: str, path: str, data: bytes | Path) -> SandboxFile:
        """Create or replace a file, in one step. A `Path` is a file here, read bit by bit."""
        response = await self._upload(_url(job_id, "files", path), path, data)
        return read(response, SandboxFile)

    async def put_archive(self, job_id: str, folder: str, archive: bytes) -> int:
        """Unpack a zip as `folder`, in the place of whatever is there. Returns how many files it
        had. A refused one changes nothing."""
        response = await self._upload(_url(job_id, "archives", folder), folder, archive)
        return read(response, Unpacked).files

    async def _upload(self, url: str, name: str, data: bytes | Path) -> httpx2.Response:
        size = (
            len(data) if isinstance(data, bytes) else (await asyncio.to_thread(data.stat)).st_size
        )
        if size > self._largest_upload:  # it is a setting of the service, so it may have grown
            health = await self.health()
            self._largest_upload = health.max_file_bytes
        if size > self._largest_upload:
            raise SandboxTooLarge(
                f"{name} is {size // _MEGABYTE} MB. The sandbox takes files up to "
                f"{self._largest_upload // _MEGABYTE} MB."
            )
        if isinstance(data, bytes):
            return await self._connection.send("PUT", url, content=data)
        headers = {"Content-Length": str(size)}
        return await self._connection.send("PUT", url, content=Pieces(data), headers=headers)

    async def get(self, job_id: str, path: str, *, max_bytes: int = LARGEST_DOWNLOAD) -> bytes:
        return await self._connection.download(_url(job_id, "files", path), path, max_bytes)

    async def list(self, job_id: str) -> FileList:
        return read(await self._connection.send("GET", f"/jobs/{job_id}/files"), FileList)

    async def delete(self, job_id: str, path: str) -> None:
        """Remove a file, or a folder with everything in it. Harmless when it is already gone."""
        try:
            await self._connection.send("DELETE", _url(job_id, "files", path))
        except SandboxFileMissing:
            pass

    async def clear(self, job_id: str) -> None:
        """End the job's programs and remove its workspace."""
        try:
            await self._connection.send("DELETE", f"/jobs/{job_id}")
        except SandboxFileMissing:
            pass

    async def discard(self, space: str) -> None:
        """Clear a workspace that nobody needs any more. What was done in it stands when that
        fails, because the sandbox removes unused workspaces by itself."""
        try:
            await self.clear(space)
        except SandboxUnavailable, SandboxRefused:
            pass

    # --- Running programs -----------------------------------------------------

    async def exec(
        self,
        job_id: str,
        argv: Sequence[str] | None = None,
        *,
        shell: str | None = None,
        timeout: float = 60,  # noqa: ASYNC109 (the service's limit, not ours)
        stdin: str = "",
        env: Mapping[str, str] | None = None,
        cwd: str = ".",
        loopback: bool = False,
    ) -> ExecResult:
        """Run a program and wait for it to end. Give `argv` or, for bash, `shell`.

        A program that fails is a result, not an error. Cancelling this call ends the program and
        everything that it started, because the service watches the connection.
        """
        body: dict[str, Any] = {
            "stdin": stdin,
            "env": dict(env or {}),
            "cwd": cwd,
            "loopback": loopback,
            "timeout_s": timeout,
        }
        body |= {"shell": shell} if shell is not None else {"argv": list(argv or [])}
        result = await self._connection.work(f"/jobs/{job_id}/exec", body, timeout, ExecResult)
        kept = without_noise(result.changed_files)
        hidden = len(result.changed_files) - len(kept) + result.changes_left_out
        return result.model_copy(update={"changed_files": kept, "hidden_changes": hidden})

    # --- Inspecting deliverables ------------------------------------------------

    async def render(
        self,
        job_id: str,
        path: str,
        *,
        dpi: int = 110,
        first_page: int = 1,
        max_pages: int = 100,
        timeout: float = 120,  # noqa: ASYNC109
    ) -> RenderResult:
        """Turn a document into a PDF and one image for each page. Fetch them with `result`."""
        body = {"path": path, "dpi": dpi, "max_pages": max_pages, "timeout_s": timeout}
        if first_page != 1:  # so that an older service understands the usual request
            body["first_page"] = first_page
        return await self._connection.work(f"/jobs/{job_id}/render", body, timeout, RenderResult)

    async def recalculate(
        self,
        job_id: str,
        path: str,
        inputs: Mapping[str, CellValue] | None = None,
        *,
        timeout: float = 120,  # noqa: ASYNC109
    ) -> RecalculateResult:
        """Change cells such as `Inputs!B2` in a copy of a spreadsheet, and see what follows."""
        body = {"path": path, "set": dict(inputs or {}), "timeout_s": timeout}
        return await self._connection.work(
            f"/jobs/{job_id}/recalculate", body, timeout, RecalculateResult
        )

    async def browse(self, job_id: str, request: BrowseRequest) -> BrowseResult:
        """Open an HTML file in Chromium and use it, once for each viewport."""
        # Only what differs from the defaults, so that an older service understands it too.
        body = request.model_dump(mode="json", exclude_defaults=True)
        body["timeout_s"] = request.timeout_s
        return await self._connection.work(
            f"/jobs/{job_id}/browse", body, request.timeout_s, BrowseResult
        )

    async def result(
        self, job_id: str, result_id: str, name: str, *, max_bytes: int = LARGEST_DOWNLOAD
    ) -> bytes:
        """A page image, PDF, recalculated copy or screenshot. The service keeps them 6 hours."""
        url = f"/jobs/{job_id}/results/{quote(result_id, safe='')}/{quote(name, safe='')}"
        return await self._connection.download(url, name, max_bytes)

    # --- Health -------------------------------------------------------------

    async def health(self) -> Health:
        return read(await self._connection.send("GET", "/health"), Health)

    async def status(self) -> SandboxStatus:
        """Never raises: a sandbox that cannot be reached is an answer too."""
        try:
            health = await self.health()
            await self.list("health-check")  # `health` does not need the token, and work does
        except (SandboxUnavailable, SandboxRefused) as error:
            return SandboxStatus(ok=False, detail=error.message)
        detail = f"{health.running} running, {health.waiting} waiting"
        if health.isolation is None:
            still = "How well the sandbox holds programs is still being checked."
            return SandboxStatus(True, detail, isolation_problem=still)
        level = "container+landlock" if health.isolation.landlock_enforced else "container"
        problems = " ".join(health.isolation.problems)
        return SandboxStatus(True, detail, isolation=level, isolation_problem=problems)


def _url(job_id: str, what: str, path: str) -> str:
    """Refuses `..` and `.` here: the HTTP client would resolve them, and ask for something else."""
    parts = PurePosixPath(path).parts
    if not parts or ".." in parts:
        raise SandboxRefused(
            f"“{path}” is not a path inside the workspace.", reason="path_not_allowed"
        )
    if len(path) > _LONGEST_PATH:
        raise SandboxRefused("This path is too long to be a file's.", reason="path_not_allowed")
    return f"/jobs/{job_id}/{what}/{quote(path, errors='replace')}"
