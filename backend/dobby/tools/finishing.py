"""Handing the work over, and sharing it out."""

from dataclasses import dataclass
from typing import Annotated, Protocol

from pydantic import Field
from sqlalchemy import select

from dobby.contract import StrandRole, Verb
from dobby.store.session import Database
from dobby.store.tables import StrandRow, ToolCallRow

from .base import ToolContext, ToolFailed, ToolResult, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn

_LONGEST_HEADLINE = 160  # characters
_MOST_WORDS = 20
_TOO_LONG = "The headline is too long. Say it in at most 20 words, and hand in again."


class SubmitArguments(Arguments):
    headline: str = Field(
        default="",
        description="The result in one sentence of at most 20 words, as the work has it.",
    )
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

    def __init__(self, database: Database) -> None:
        self._database = database

    async def __call__(self, ctx: ToolContext, args: SubmitArguments) -> ToolResult:
        if ctx.role != StrandRole.LEAD:
            return ToolResult("Reported.", {"report": args.report})
        headline = " ".join(args.headline.split())
        if len(headline) > _LONGEST_HEADLINE or len(headline.split()) > _MOST_WORDS:
            if not await self._was_told(ctx):
                raise ToolFailed(_TOO_LONG)
            headline = ""  # code words the result then: a sentence is not worth another step
        return ToolResult("Handed in for checking.", {"report": args.report, "headline": headline})

    async def _was_told(self, ctx: ToolContext) -> bool:
        """Whether this agent has been asked for a shorter one before."""
        told = select(ToolCallRow.id).where(
            ToolCallRow.strand_id == ctx.strand_id,
            ToolCallRow.tool == self.name,
            ToolCallRow.id != ctx.call_id,
            ToolCallRow.result.contains(_TOO_LONG),
        )
        async with self._database.session() as session:
            return await session.scalar(told.limit(1)) is not None


LineNumber = Annotated[int, Field(ge=1, le=10_000)]


class Assignment(Arguments):
    title: str = Field(min_length=3, max_length=100, description="Such as “Delivery terms of A”.")
    task: str = Field(
        min_length=10,
        max_length=6_000,
        description="All the assistant needs: question, period, definitions, what to report.",
    )
    report: str = Field(
        default="",
        max_length=1_000,
        description="What the report should look like, such as the columns of a table.",
    )
    lines: list[LineNumber] = Field(default=[], description="Of the brief. Empty: all.")
    sources: list[str] = Field(default=[], description="Such as “7” or “7: Costs”.")
    facts: list[str] = Field(default=[], description="“c12”, or the name of a shared fact.")
    materials: list[str] = Field(
        default=[], description="Letters of the person's files it may read. Empty: all."
    )


@dataclass(frozen=True)
class CrewNews:
    """What the lead hears about its assistants."""

    text: str
    reported: list[str]  # ids of those whose reports are in the text


def report_of(strand: StrandRow) -> str:
    """Marked as somebody else's words, because it may carry those of a web page."""
    return outside(f"the assistant {strand.title}", strand.result)


class AssistantTeam(Protocol):
    """The engine, which alone can start other agents."""

    async def work_on(self, ctx: ToolContext, assignments: list[Assignment]) -> CrewNews:
        """Returns when all have reported, or earlier when the lead has to hear something."""
        ...

    async def wait(self) -> CrewNews: ...

    async def tell(self, ctx: ToolContext, names: list[str], text: str) -> str:
        """Also sets one to work again that has reported."""
        ...

    async def stop(self, names: list[str]) -> CrewNews: ...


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
        news = await self._team.work_on(ctx, args.assignments)
        return ToolResult(news.text, {"reported": news.reported})
