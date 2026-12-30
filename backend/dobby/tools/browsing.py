"""Trying out web pages in the sandbox."""

import json
from typing import Literal

from pydantic import Field

from dobby.sandbox.browser_models import BrowseRequest, BrowseResult, Step, Visit

from .base import ToolContext, ToolResult, in_one_line, middle_out, outside
from .builtin import Arguments, BuiltIn
from .workspace import Workspace

_MOST_FINDINGS = 12


class BrowseStep(Arguments):
    do: Literal[
        "click", "fill", "select", "press", "check", "hover", "goto", "wait_for", "read_text",
        "expect_visible", "expect_hidden", "expect_text", "screenshot",
    ]  # fmt: skip
    target: str = Field(default="", description="Playwright selector, such as text=Save.")
    value: str = Field(default="", description="Text, option, key or page, depending on `do`.")


class BrowseLocalArguments(Arguments):
    path: str = Field(min_length=1, description="An HTML file in the workspace.")
    root: str = Field(default=".", description="Folder that is served as the site.")
    steps: list[BrowseStep] = Field(default=[], max_length=40)


class BrowseLocal(BuiltIn):
    name = "browse_local"
    schema = BrowseLocalArguments

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    async def __call__(self, ctx: ToolContext, args: BrowseLocalArguments) -> ToolResult:
        await ctx.say(f"Trying out {args.path} on a desktop and a phone")
        await self._workspace.prepare(ctx.job_id, ctx.epoch)
        steps = [Step(do=step.do, target=step.target, value=step.value) for step in args.steps]
        result = await self._workspace.sandbox.browse(
            ctx.job_id, BrowseRequest(path=args.path, root=args.root, steps=steps)
        )
        problems = sum(len(_problems(visit)) for visit in result.visits)
        return ToolResult(_visits(result), {"path": args.path, "problems": problems})


def _visits(result: BrowseResult) -> str:
    parts = []
    for visit in result.visits:
        view = visit.viewport
        title = in_one_line(visit.title)
        lines = [f"{view.name} ({view.width}x{view.height}), title “{title}”"]
        lines += [
            f"- step {step.index} {step.do}: {'ok' if step.ok else 'FAILED'} "
            f"{step.error or step.text}".rstrip()
            for step in visit.steps
        ]
        lines += [f"- {problem}" for problem in _problems(visit)[:_MOST_FINDINGS]] or [
            "- no problems found"
        ]
        parts.append("\n".join(lines))
    if result.visits:
        text = middle_out(result.visits[0].text)
        parts.append(f"Text on the page:\n{outside('the page', text)}")
    return "\n\n".join(parts)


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
    if visit.accessibility_error:
        found.append(f"accessibility was not checked: {visit.accessibility_error}")
    return found
