"""Handing the work over, and sharing it out."""

from dataclasses import dataclass
from typing import Annotated, Protocol

from pydantic import Field
from sqlalchemy import select

from dobby.contract import Deliverable, StrandRole, Verb
from dobby.deliverables.formats import media_type
from dobby.deliverables.service import Deliverables
from dobby.store.session import Database
from dobby.store.tables import StrandRow, ToolCallRow

from .base import ToolContext, ToolFailed, ToolResult, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn

WAITING = "Waiting for its assistants"  # how many still work stands beside it, and changes
_LONGEST_HEADLINE = 160  # characters
_MOST_WORDS = 20
_TOO_LONG = "The headline is too long. Say it in at most 20 words, and hand in again."


class SubmitArguments(Arguments):
    headline: str = Field(
        default="",
        description="The result as the work has it, in 20 words at most.",
    )
    report: str = Field(
        default="",
        max_length=20_000,
        description="Open points and what would settle them. An assistant: its findings.",
    )
    left: str = Field(
        default="", description='Why findings stay as they are, a line each: "2: reason"'
    )


class Submit(BuiltIn):
    """Asks for the checks. It cannot say that the job is complete, because no agent can."""

    name = "submit"
    schema = SubmitArguments
    verb = Verb.DRAFT
    roles = EVERY_AGENT

    def __init__(self, database: Database, deliverables: Deliverables) -> None:
        self._database = database
        self._deliverables = deliverables

    async def __call__(self, ctx: ToolContext, args: SubmitArguments) -> ToolResult:
        if ctx.role != StrandRole.LEAD:
            return ToolResult("Reported.", {"report": args.report})
        empty = [
            each for each in await self._deliverables.of_job(ctx.job_id) if not each.current_version
        ]
        # Once, because what goes into it may rest on an answer that the job waits for.
        if empty and not await self._was_told(ctx, said := _still_empty(empty)):
            raise ToolFailed(said)
        headline = " ".join(args.headline.split())
        if len(headline) > _LONGEST_HEADLINE or len(headline.split()) > _MOST_WORDS:
            if not await self._was_told(ctx, _TOO_LONG):
                raise ToolFailed(_TOO_LONG)
            headline = ""  # code words the result then: a sentence is not worth another step
        return ToolResult(
            "Handed in for checking.",
            {"report": args.report, "headline": headline, "left": args.left},
        )

    async def _was_told(self, ctx: ToolContext, words: str) -> bool:
        """Whether this agent has been sent back with these words before."""
        told = select(ToolCallRow.id).where(
            ToolCallRow.strand_id == ctx.strand_id,
            ToolCallRow.tool == self.name,
            ToolCallRow.id != ctx.call_id,
            ToolCallRow.result.contains(words, autoescape=True),
        )
        async with self._database.session() as session:
            return await session.scalar(told.limit(1)) is not None


def _still_empty(files: list[Deliverable]) -> str:
    """Which promised files nobody has written, and what fills each."""
    named = "; ".join(f"{each.filename}: {_filled_by(each)}" for each in files)
    return (
        f"Promised and still empty: {named}. Do that first. If it cannot be done, or has to wait "
        "for an answer, submit again and say so in the report."
    )


def _filled_by(file: Deliverable) -> str:
    if file.base:
        return (
            f"change its copy in work/ with run_code, then register_file with changes {file.base}"
        )
    if media_type(file.filename).startswith("text/"):
        return "write_deliverable"
    return "make it with run_code, then register_file"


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
        await ctx.say(WAITING)
        news = await self._team.work_on(ctx, args.assignments)
        return ToolResult(news.text, {"reported": news.reported})
