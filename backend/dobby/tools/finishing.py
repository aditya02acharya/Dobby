"""Handing the work over, and sharing it out."""

from typing import Protocol

from pydantic import Field

from dobby.contract import StrandRole, Verb

from .base import ToolContext, ToolResult
from .builtin import EVERY_AGENT, Arguments, BuiltIn


class SubmitArguments(Arguments):
    report: str = Field(
        default="",
        max_length=20_000,
        description="Open points and what would settle them. An assistant gives its findings here.",
    )


class Submit(BuiltIn):
    """Asks for the checks. It cannot say that the job is complete, because no agent can."""

    name = "submit"
    schema = SubmitArguments
    verb = Verb.DRAFT
    roles = EVERY_AGENT

    async def __call__(self, ctx: ToolContext, args: SubmitArguments) -> ToolResult:
        text = "Handed in for checking." if ctx.role == StrandRole.LEAD else "Reported."
        return ToolResult(text, {"report": args.report})


class Assignment(Arguments):
    title: str = Field(min_length=3, max_length=100, description="Such as “Delivery terms of A”.")
    task: str = Field(
        min_length=10,
        max_length=6_000,
        description="All the assistant needs: question, period, definitions, what to report.",
    )


class AssistantTeam(Protocol):
    """The engine, which alone can start other agents."""

    async def work_on(self, ctx: ToolContext, assignments: list[Assignment]) -> list[str]:
        """The report of each assistant, in the order of the assignments."""
        ...


class DelegateArguments(Arguments):
    assignments: list[Assignment] = Field(min_length=1, max_length=8)


class Delegate(BuiltIn):
    name = "delegate"
    schema = DelegateArguments

    def __init__(self, team: AssistantTeam) -> None:
        self._team = team

    async def __call__(self, ctx: ToolContext, args: DelegateArguments) -> ToolResult:
        titles = ", ".join(assignment.title for assignment in args.assignments)
        await ctx.say(f"{len(args.assignments)} assistants are reading: {titles}")
        reports = await self._team.work_on(ctx, args.assignments)
        parts = [
            f"## {assignment.title}\n{report}"
            for assignment, report in zip(args.assignments, reports, strict=True)
        ]
        return ToolResult("\n\n".join(parts), {"assignments": len(reports)})
