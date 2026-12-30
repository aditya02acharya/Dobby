"""Running programs in the sandbox."""

from typing import Literal

from pydantic import Field

from dobby.contract import Verb
from dobby.deliverables import Deliverables
from dobby.sandbox.errors import SandboxUnavailable
from dobby.sandbox.models import ExecResult

from .base import ToolContext, ToolFailed, ToolResult, middle_out, outside
from .builtin import Arguments, BuiltIn
from .delivering import named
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
            lines.append(f"{name}:\n{outside('the program', middle_out(output))}")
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
