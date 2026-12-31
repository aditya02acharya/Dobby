"""Rendering, recalculating and browsing: fixed worker programs, confined like any other.

A worker may read the workspace but only write to a new result directory. The job's own programs
cannot reach that directory, so they cannot alter what a check looks at.
"""

import asyncio
import json
from collections.abc import Callable
from typing import Any

from .browser_models import BrowseRequest, BrowseResult
from .confinement import AGENT_PYTHON, WORKERS, Program
from .errors import CouldNotProcess, NotAllowed, NotStarted, SandboxError
from .models import (
    RecalculateRequest,
    RecalculateResult,
    RenderRequest,
    RenderResult,
)
from .runner import Runner
from .tree import split
from .workspace import Workspace

_OFFICE_PYTHON = "/usr/bin/python3"  # the one that LibreOffice's `uno` module belongs to
_MOST_BROWSERS = 2  # at once: a third finds no threads left under `Settings.max_processes`
_MAX_REPORT_BYTES = 32 * 1024 * 1024

type Report = dict[str, Any]
type Describe = Callable[[str], dict[str, Any]]
"""Turns the name of a file the worker made into its size and hash."""


class Inspector:
    def __init__(self, runner: Runner) -> None:
        self._runner = runner
        self._browsers = asyncio.Semaphore(_MOST_BROWSERS)

    async def render(self, job: str, workspace: Workspace, request: RenderRequest) -> RenderResult:
        def complete(report: Report, describe: Describe) -> Report:
            pages = [{**page, **describe(page["name"])} for page in report["pages"]]
            return {**report, "pages": pages, "pdf": describe("document.pdf")}

        task = {
            "source": _checked(workspace, request.path),
            "root": str(workspace.files.root),
            "dpi": request.dpi,
            "first_page": request.first_page,
            "max_pages": request.max_pages,
        }
        argv = [AGENT_PYTHON, str(WORKERS / "render.py")]
        report = await self._work(job, workspace, argv, task, request.timeout_s, complete)
        return RenderResult.model_validate(report)

    async def recalculate(
        self, job: str, workspace: Workspace, request: RecalculateRequest
    ) -> RecalculateResult:
        def complete(report: Report, describe: Describe) -> Report:
            truncated = report["formula_count"] > len(report["formulas"])
            return {**report, "file": describe(report["file"]), "truncated": truncated}

        source = _checked(workspace, request.path)
        task = {"do": "recalculate", "source": source, "set": request.set}
        argv = [_OFFICE_PYTHON, str(WORKERS / "office.py")]
        report = await self._work(job, workspace, argv, task, request.timeout_s, complete)
        return RecalculateResult.model_validate(report)

    async def browse(self, job: str, workspace: Workspace, request: BrowseRequest) -> BrowseResult:
        def complete(report: Report, describe: Describe) -> Report:
            for visit in report["visits"]:
                visit["screenshots"] = [describe(name) for name in visit["screenshots"]]
            return report

        _checked(workspace, request.path)
        root = [] if request.root in (".", "") else split(request.root)
        page = split(request.path)
        if page[: len(root)] != root:
            raise NotAllowed(f"{request.path!r} is not inside the web root {request.root!r}.")
        task = {
            **request.model_dump(exclude={"path", "root", "timeout_s"}),
            "root": str(workspace.files.root.joinpath(*root)),
            "page": "/".join(page[len(root) :]),
        }
        argv = [AGENT_PYTHON, str(WORKERS / "browse.py")]
        async with self._browsers:
            report = await self._work(job, workspace, argv, task, request.timeout_s, complete)
        return BrowseResult.model_validate(report)

    async def _work(
        self,
        job: str,
        workspace: Workspace,
        argv: list[str],
        task: dict[str, Any],
        timeout_s: float,
        complete: Callable[[Report, Describe], Report],
    ) -> Report:
        """Run a worker, then add the size and hash of the files it made to its report."""
        result_id = workspace.new_result()
        out = workspace.results.root / result_id
        program = Program(
            argv=argv,
            cwd=out,
            timeout_s=timeout_s,
            read=[workspace.files.root],
            write=[out],
            stdin=json.dumps({**task, "out": str(out)}).encode(),
        )
        outcome = await self._runner.run(job, f"inspect-{result_id}", program)
        if outcome.stopped_by == "timeout":
            raise CouldNotProcess(f"The file was not finished within {timeout_s:.0f} seconds.")
        if outcome.stopped_by:
            raise CouldNotProcess(f"The work was stopped ({outcome.stopped_by}).")
        if outcome.out_of_memory:
            raise CouldNotProcess("The sandbox ran out of memory while working on this file.")

        def collect() -> Report:
            report = _read_report(workspace, result_id, outcome.stderr.text)

            def describe(name: str) -> dict[str, Any]:
                return workspace.result_file(result_id, name).model_dump()

            return {**complete(report, describe), "result_id": result_id}

        return await asyncio.to_thread(collect)


def _checked(workspace: Workspace, path: str) -> str:
    """The absolute path of an existing regular file that is reached without links."""
    with workspace.files.open(path):
        return str(workspace.files.root.joinpath(*split(path)))


def _read_report(workspace: Workspace, result_id: str, log: str) -> Report:
    try:
        with workspace.results.open(f"{result_id}/report.json") as stream:
            report = json.loads(stream.read(_MAX_REPORT_BYTES))
    except (SandboxError, ValueError) as error:
        raise CouldNotProcess("The worker ended without a report.", log=log[-2000:]) from error
    if report.get("not_started"):
        raise NotStarted(report["error"], log=log[-2000:])
    if "error" in report:
        raise CouldNotProcess(report["error"], log=log[-2000:])
    return report
