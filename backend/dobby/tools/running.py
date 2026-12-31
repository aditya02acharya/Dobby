"""Running programs in the sandbox."""

from contextlib import suppress
from typing import Literal

from pydantic import Field

from dobby.contract import Verb
from dobby.deliverables.service import Deliverables
from dobby.sandbox.errors import SandboxRefused, SandboxUnavailable
from dobby.sandbox.models import ExecResult

from .base import (
    ToolContext,
    ToolFailed,
    ToolResult,
    middle_out,
    outside,
    path_in_one_line,
)
from .builtin import Arguments, BuiltIn
from .delivering import named
from .workcopy import WORK, WorkCopies
from .workspace import DELIVERABLES, Workspace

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

    def __init__(
        self, workspace: Workspace, deliverables: Deliverables, copies: WorkCopies
    ) -> None:
        self._workspace = workspace
        self._copies = copies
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
        except BaseException as error:  # also when the work is paused in the middle of it
            self._copies.not_kept(ctx.job_id)
            if not isinstance(error, SandboxUnavailable):
                raise
            raise ToolFailed(
                f"{error.message} The program may have run in part. Files it wrote before that "
                "are still there: look with list_files, then run it again if it is needed."
            ) from error
        if ctx.to_change:
            await self._keep(ctx, result)
        changed = result.changed_files[:_MOST_FILES]
        data = {
            "exit_code": result.exit_code,
            "seconds": round(result.duration_ms / 1000, 1),
            "files": [f"{each.change} {path_in_one_line(each.path)}" for each in changed],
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

    async def _keep(self, ctx: ToolContext, result: ExecResult) -> None:
        """What the program changed in the copies of the person's files, for when the sandbox has
        forgotten them. When it is away now, the next run or the end of the step tries again."""
        changed = [file.path for file in result.changed_files]
        # Not every change is listed, and those in caches never are.
        known = None if result.changes_left_out else changed
        with suppress(SandboxUnavailable, SandboxRefused):
            await self._copies.keep(ctx.job_id, known, epoch=ctx.epoch)

    async def _changed_deliverables(self, job_id: str, result: ExecResult) -> list[str]:
        """Files this run wrote that are deliverables, which only `register_file` makes current."""
        known = await self._deliverables.of_job(job_id)
        paths = [
            path_in_one_line(file.path)
            for file in result.changed_files
            if file.change != "deleted"
            and not file.path.startswith(f"{DELIVERABLES}/")
            and (named(known, file.path) or file.path.startswith(f"{WORK}/"))
        ]
        return paths[:10]


def _report(result: ExecResult, limit: int) -> str:
    lines = [_ending(result, limit)]
    for name, output in (("Output", result.stdout), ("Errors", result.stderr)):
        if output.strip():
            lines.append(f"{name}:\n{outside('the program', middle_out(output))}")
    if result.changed_files:
        files = [
            f"- {file.change}: {path_in_one_line(file.path)}"
            for file in result.changed_files[:_MOST_FILES]
        ]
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
    if result.too_many_processes:
        return "Stopped, because it had too many processes at once. Start fewer of them."
    if result.disk_full:
        return "The workspace is full. Delete files that are no longer needed."
    return "It ran." if result.exit_code == 0 else f"It failed with exit code {result.exit_code}."
