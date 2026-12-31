"""Trying out web pages in the sandbox."""

import json
from contextlib import suppress
from pathlib import PurePosixPath
from typing import Literal

from pydantic import Field

from dobby.deliverables.preview import AS_SHOWN
from dobby.sandbox.browser_models import BrowseRequest, BrowseResult, Step, StepResult, Visit
from dobby.sandbox.errors import SandboxFileMissing
from dobby.store.blobs import Blobs

from .base import Picture, ToolContext, ToolFailed, ToolResult, in_one_line, middle_out, outside
from .builtin import Arguments, BuiltIn
from .seeing import as_picture
from .workspace import DELIVERABLES, Workspace

_MOST_FINDINGS = 12
_TRYING_S = 240.0  # for a page with many controls


class BrowseStep(Arguments):
    do: Literal[
        "click", "fill", "select", "press", "check", "hover", "goto", "wait_for", "read_text",
        "expect_visible", "expect_hidden", "expect_text", "expect_value", "reload", "screenshot",
    ]  # fmt: skip
    target: str = Field(default="", description="Playwright selector, such as text=Save.")
    value: str = Field(
        default="",
        description="Text, option, key or page; for expect_value attribute=value, as value=12.",
    )


class BrowseLocalArguments(Arguments):
    path: str = Field(min_length=1, description="An HTML file in the workspace.")
    root: str = Field(default=".", description="Folder that is served as the site.")
    steps: list[BrowseStep] = Field(default=[], max_length=40)
    for_use: bool = Field(
        default=False,
        description="True for a page for use: opened as the person will see it. Without steps, "
        "every control is tried by mouse and keyboard.",
    )


class BrowseLocal(BuiltIn):
    name = "browse_local"
    schema = BrowseLocalArguments

    def __init__(self, workspace: Workspace, blobs: Blobs) -> None:
        self._workspace = workspace
        self._blobs = blobs

    async def __call__(self, ctx: ToolContext, args: BrowseLocalArguments) -> ToolResult:
        await ctx.say(f"Trying out {PurePosixPath(args.path).name} on a desktop and a phone")
        steps = [Step(do=step.do, target=step.target, value=step.value) for step in args.steps]
        request = BrowseRequest(path=args.path, root=args.root, steps=steps)
        if args.for_use:
            shown = {**AS_SHOWN, "operate": not steps, "timeout_s": _TRYING_S}
            request = request.model_copy(update=shown)
        missing = await self._workspace.prepare(ctx.job_id, ctx.epoch)
        try:
            result = await self._open(ctx.job_id, request)
        except SandboxFileMissing as error:
            raise ToolFailed(missing or error.message) from error
        problems = sum(len(_problems(visit)) for visit in result.visits)
        pictures = await self._pictures(ctx, result) if ctx.sees else ()
        data = {"path": args.path, "problems": problems}
        return ToolResult(_visits(result), data, pictures=pictures)

    async def _open(self, job_id: str, request: BrowseRequest) -> BrowseResult:
        """Also a deliverable that is given by its name, as write_deliverable was given it."""
        try:
            return await self._workspace.sandbox.browse(job_id, request)
        except SandboxFileMissing:
            if "/" in request.path or request.root != ".":
                raise
            named = request.model_copy(update={"path": f"{DELIVERABLES}/{request.path}"})
            with suppress(SandboxFileMissing):
                return await self._workspace.sandbox.browse(job_id, named)
            raise

    async def _pictures(self, ctx: ToolContext, result: BrowseResult) -> tuple[Picture, ...]:
        """How it looked at the end, at each size."""
        taken = []
        for visit in result.visits:
            if not visit.screenshots:
                continue
            last = visit.screenshots[-1].name
            data = await self._workspace.sandbox.result(ctx.job_id, result.result_id, last)
            when = "after the steps" if visit.steps else "as it opened"
            taken.append(
                await as_picture(self._blobs, data, f"The page on a {visit.viewport.name}, {when}")
            )
        return tuple(taken)


def _visits(result: BrowseResult) -> str:
    parts = []
    for visit in result.visits:
        view = visit.viewport
        title = in_one_line(visit.title)
        lines = [f"{view.name} ({view.width}x{view.height}), title “{title}”"]
        lines += [
            f"- step {step.index} {step.do}: {_ending(step)} {step.error or step.text}".rstrip()
            for step in visit.steps
        ]
        lines += [f"- {problem}" for problem in _problems(visit)[:_MOST_FINDINGS]] or [
            "- no problems found"
        ]
        if visit.controls:
            lines.append(f"- {len({c.selector for c in visit.controls})} controls tried")
        if visit.controls_untried:
            names = ", ".join(repr(in_one_line(name)) for name in visit.controls_untried)
            lines.append(f"- there was no time to try these in every way: {names}")
        parts.append("\n".join(lines))
    if result.visits:
        text = middle_out(result.visits[0].text)
        parts.append(f"Text on the page:\n{outside('the page', text)}")
    return "\n\n".join(parts)


def _ending(step: StepResult) -> str:
    if step.timed_out:
        return "ran out of time, so nobody knows"
    return "ok" if step.ok else "FAILED"


def _problems(visit: Visit) -> list[str]:
    found = [
        f"console {line.level}: {line.text}"
        for line in visit.console
        if line.level in ("error", "exception")
    ]
    found += [
        f"could not load {json.dumps(request.url)}: "
        f"{'needs the internet, not checked' if request.reason == 'offline' else 'missing'}"
        for request in visit.failed_requests
    ]
    found += [f"broken image {image}" for image in visit.broken_images]
    if visit.overflows_sideways:
        found.append("the page is wider than the screen")
    found += [
        f"accessibility, {finding.impact}: {finding.help} ({finding.count})"
        for finding in visit.accessibility
    ]
    broken = {f"{each.name!r} by {each.by}: {each.error}" for each in visit.controls if each.error}
    found += [f"control {each}" for each in sorted(broken)]
    idle = {each.name for each in visit.controls if not each.changed and not each.error}
    found += [f"nothing changed on pressing {in_one_line(name)!r}" for name in sorted(idle)]
    found += [f"{in_one_line(name)!r} could never be used" for name in visit.controls_left]
    if visit.accessibility_error:
        found.append(f"accessibility was not checked: {visit.accessibility_error}")
    return found
