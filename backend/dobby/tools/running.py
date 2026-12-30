"""Running programs and trying out web pages, in the sandbox."""

import json
from typing import Literal

from pydantic import Field

from dobby.contract import Verb
from dobby.deliverables import Deliverables
from dobby.sandbox.errors import SandboxUnavailable
from dobby.sandbox.models import BrowseResult, ExecResult, Step, Visit

from .base import ToolContext, ToolFailed, ToolResult, in_one_line, outside
from .builtin import Arguments, BuiltIn
from .workspace import DELIVERABLES, Workspace
from .writing import named

_MOST_OUTPUT = 12_000  # characters of each stream; the rest can be written to a file and read
_MOST_FINDINGS = 12
_MOST_FILES = 50  # named to the agent and in the record; a program can write hundreds of thousands


class RunCodeArguments(Arguments):
    code: str = Field(min_length=1, description="The whole program.")
    language: Literal["python", "bash"] = "python"
    purpose: str = Field(
        default="", max_length=120, description='What it is for: "Totalling the costs by region".'
    )
    timeout_seconds: int = Field(default=120, ge=1, le=900)
    server: bool = Field(default=False, description="True to start and test a server on localhost.")


class RunCode(BuiltIn):
    """It can change files, and running half of a program twice may not be harmless. So after an
    interruption the agent looks at what is there instead of the engine running it again."""

    name = "run_code"
    schema = RunCodeArguments
    verb = Verb.DRAFT
    effect = True

    def __init__(self, workspace: Workspace, deliverables: Deliverables) -> None:
        self._workspace = workspace
        self._deliverables = deliverables

    async def __call__(self, ctx: ToolContext, args: RunCodeArguments) -> ToolResult:
        await ctx.say(args.purpose or "Running a program")
        missing = await self._workspace.prepare(ctx.job_id, ctx.epoch)
        # Through standard input, because command lines are visible to other jobs' programs.
        argv = ["python", "-"] if args.language == "python" else ["bash", "-s"]
        try:
            result = await self._workspace.sandbox.exec(
                ctx.job_id,
                argv,
                stdin=args.code,
                timeout=args.timeout_seconds,
                loopback=args.server,
            )
        except SandboxUnavailable as error:
            raise ToolFailed(
                f"{error.message} The program may have run in part. Files it wrote before that "
                "are still there: look with list_files, then run it again if it is needed."
            ) from error
        data = {
            "exit_code": result.exit_code,
            "seconds": round(result.duration_ms / 1000, 1),
            "files": [f"{file.change} {file.path}" for file in result.changed_files[:_MOST_FILES]],
        }
        report = _report(result, args.timeout_seconds)
        if missing:
            report += f"\n{missing}"
        if not_handed_over := await self._changed_deliverables(ctx.job_id, result):
            report += (
                f"\nNot handed over yet: {', '.join(not_handed_over)}. What a program writes "
                "reaches the person only when you call register_file with that path."
            )
        return ToolResult(report, data, failed=not result.ok)

    async def _changed_deliverables(self, job_id: str, result: ExecResult) -> list[str]:
        """Files this run wrote that are deliverables, which only `register_file` makes current."""
        known = await self._deliverables.of_job(job_id)
        paths = [
            file.path
            for file in result.changed_files
            if file.change != "deleted"
            and not file.path.startswith(f"{DELIVERABLES}/")
            and named(known, file.path)
        ]
        return paths[:10]


def _report(result: ExecResult, limit: int) -> str:
    lines = [_ending(result, limit)]
    for name, output in (("Output", result.stdout), ("Errors", result.stderr)):
        if output.strip():
            lines.append(f"{name}:\n{outside('the program', _middle_out(output))}")
    if result.changed_files:
        files = [f"- {file.change}: {file.path}" for file in result.changed_files[:_MOST_FILES]]
        if (more := len(result.changed_files) - _MOST_FILES) > 0:
            files.append(f"- and {more:,} more")
        lines.append("\n".join(["Files:", *files]))
    elif result.ok and not result.stdout.strip():
        lines.append("It printed nothing and changed no files.")
    return "\n".join(lines)


def _ending(result: ExecResult, limit: int) -> str:
    if result.timed_out:
        return f"Stopped after {limit} seconds. Make it faster, or allow more time."
    if result.out_of_memory:
        return "It ran out of memory. Work on the data in smaller parts."
    if result.disk_full:
        return "The workspace is full. Delete files that are no longer needed."
    return "It ran." if result.exit_code == 0 else f"It failed with exit code {result.exit_code}."


def _middle_out(text: str) -> str:
    if len(text) <= _MOST_OUTPUT:
        return text
    half = _MOST_OUTPUT // 2
    return f"{text[:half]}\n[… {len(text) - 2 * half:,} characters left out …]\n{text[-half:]}"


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
            ctx.job_id, args.path, root=args.root, steps=steps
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
        text = _middle_out(result.visits[0].text)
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
