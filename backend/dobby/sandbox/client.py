"""Talks to the sandbox service.

A job's files there are a working copy: the service removes them after three unused days. The
caller keeps the originals and uploads them again when `list` no longer shows them.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote

import httpx2

from .connection import Connection, read
from .errors import SandboxFileMissing, SandboxRefused, SandboxTooLarge, SandboxUnavailable
from .models import (
    BrowseResult,
    CellValue,
    ExecResult,
    FileList,
    Health,
    RecalculateResult,
    RenderResult,
    SandboxFile,
    Step,
    Viewport,
)
from .noise import without_noise

_MEGABYTE = 1024 * 1024
LARGEST_UPLOAD = 256 * _MEGABYTE  # the service's own limit
LARGEST_DOWNLOAD = 100 * _MEGABYTE
_LONGEST_PATH = 4096  # what Linux accepts


@dataclass(frozen=True)
class SandboxStatus:
    """The sandbox in the words of the system page."""

    ok: bool
    detail: str
    isolation: str = "unknown"  # "container" | "container+landlock" | "unknown"
    isolation_detail: str = ""


class Sandbox:
    """`read_token` is asked again when a token is refused."""

    def __init__(
        self,
        url: str,
        read_token: Callable[[], str | None],
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._connection = Connection(url, read_token, transport)

    async def close(self) -> None:
        await self._connection.close()

    # --- Files --------------------------------------------------------------

    async def put(self, job_id: str, path: str, data: bytes) -> SandboxFile:
        """Create or replace a file, in one step."""
        if len(data) > LARGEST_UPLOAD:
            raise SandboxTooLarge(
                f"{path} is {len(data) // _MEGABYTE} MB. The sandbox takes files up to "
                f"{LARGEST_UPLOAD // _MEGABYTE} MB."
            )
        response = await self._connection.send("PUT", _file_url(job_id, path), content=data)
        return read(response, SandboxFile)

    async def get(self, job_id: str, path: str, *, max_bytes: int = LARGEST_DOWNLOAD) -> bytes:
        return await self._connection.download(_file_url(job_id, path), path, max_bytes)

    async def list(self, job_id: str) -> FileList:
        return read(await self._connection.send("GET", f"/jobs/{job_id}/files"), FileList)

    async def delete(self, job_id: str, path: str) -> None:
        """Remove a file, or a folder with everything in it. Harmless when it is already gone."""
        try:
            await self._connection.send("DELETE", _file_url(job_id, path))
        except SandboxFileMissing:
            pass

    async def clear(self, job_id: str) -> None:
        """End the job's programs and remove its workspace."""
        try:
            await self._connection.send("DELETE", f"/jobs/{job_id}")
        except SandboxFileMissing:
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
        max_pages: int = 100,
        timeout: float = 120,  # noqa: ASYNC109
    ) -> RenderResult:
        """Turn a document into a PDF and one image for each page. Fetch them with `result`."""
        body = {"path": path, "dpi": dpi, "max_pages": max_pages, "timeout_s": timeout}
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

    async def browse(
        self,
        job_id: str,
        path: str,
        *,
        root: str = ".",
        steps: Sequence[Step] = (),
        viewports: Sequence[Viewport] = (),
        color_scheme: str = "light",
        reduced_motion: bool = False,
        accessibility: bool = True,
        timeout: float = 90,  # noqa: ASYNC109
    ) -> BrowseResult:
        """Open an HTML file in Chromium and carry out `steps`, once for each viewport.

        Without `viewports` the service uses a desktop and a phone.
        """
        body: dict[str, Any] = {
            "path": path,
            "root": root,
            "steps": [step.model_dump() for step in steps],
            "color_scheme": color_scheme,
            "reduced_motion": reduced_motion,
            "accessibility": accessibility,
            "timeout_s": timeout,
        }
        if viewports:
            body["viewports"] = [viewport.model_dump() for viewport in viewports]
        return await self._connection.work(f"/jobs/{job_id}/browse", body, timeout, BrowseResult)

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
            return SandboxStatus(True, detail, isolation_detail="Isolation is still being checked.")
        level = "container+landlock" if health.isolation.landlock_enforced else "container"
        problems = " ".join(health.isolation.problems)
        return SandboxStatus(
            ok=True,
            detail=detail,
            isolation=level,
            isolation_detail=problems or "Every attempt to get out of the sandbox was refused.",
        )


def _file_url(job_id: str, path: str) -> str:
    """Refuses `..` and `.` here: the HTTP client would resolve them, and ask for something else."""
    parts = PurePosixPath(path).parts
    if not parts or ".." in parts:
        raise SandboxRefused(
            f"“{path}” is not a path inside the workspace.", reason="path_not_allowed"
        )
    if len(path) > _LONGEST_PATH:
        raise SandboxRefused("This path is too long to be a file's.", reason="path_not_allowed")
    return f"/jobs/{job_id}/files/{quote(path, errors='replace')}"
