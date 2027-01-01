"""Handing the work over, and sharing it out."""

from collections.abc import Collection
from contextlib import suppress
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Annotated, Protocol

from pydantic import Field
from sqlalchemy import func, select

from dobby.contract import Deliverable, StrandRole, Verb
from dobby.core.errors import DobbyError
from dobby.deliverables.formats import is_page, media_type, safe_filename
from dobby.deliverables.page_look import look_at_page
from dobby.deliverables.page_sources import unknown_sources
from dobby.deliverables.service import Deliverables
from dobby.sandbox.client import Sandbox
from dobby.store.session import Database
from dobby.store.tables import ClaimRow, JobRow, RoundRow, StrandRow, ToolCallRow

from .base import ToolContext, ToolFailed, ToolResult, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn

WAITING = "Waiting for its assistants"  # how many still work stands beside it, and changes
_LONGEST_HEADLINE = 160  # characters
_MOST_WORDS = 20
_TOO_LONG = "The headline is too long. Say it in at most 20 words, and hand in again."
_MOST_MENDED = 2  # times in a round that the faults of pages are given back
_TO_MEND = "Not handed in yet. Opening and trying the file that you registered found this."
_MEND = "Mend each MEND in what makes the page, register it again, look at it, and submit."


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

    def __init__(self, database: Database, deliverables: Deliverables, sandbox: Sandbox) -> None:
        self._database = database
        self._deliverables = deliverables
        self._sandbox = sandbox

    async def __call__(self, ctx: ToolContext, args: SubmitArguments) -> ToolResult:
        if ctx.role != StrandRole.LEAD:
            return ToolResult("Reported.", {"report": args.report})
        files = await self._deliverables.of_job(ctx.job_id)
        empty = [each for each in files if not each.current_version]
        # Once, because what goes into it may rest on an answer that the job waits for.
        if empty and not await self._was_told(ctx, said := _still_empty(empty)):
            raise ToolFailed(said)
        headline = " ".join(args.headline.split())
        if len(headline) > _LONGEST_HEADLINE or len(headline.split()) > _MOST_WORDS:
            if not await self._was_told(ctx, _TOO_LONG):
                raise ToolFailed(_TOO_LONG)
            headline = ""  # code words the result then: a sentence is not worth another step
        remarks = await self._try_pages(ctx, files)
        return ToolResult(
            "\n".join(["Handed in for checking.", *remarks]),
            {"report": args.report, "headline": headline, "left": args.left},
        )

    async def _try_pages(self, ctx: ToolContext, files: Collection[Deliverable]) -> list[str]:
        """What the maker of each page may still want to look at. Its faults go back, twice in a
        round; after that the checks find them once more, and the person hears of them."""
        pages = [
            each
            for each in files
            if each.current_version and not each.base and is_page(each.kind, each.filename)
        ]
        if not pages:
            return []
        told = await self._times_to_mend(ctx)
        if told >= _MOST_MENDED:
            return []
        await ctx.say("Trying the page")
        async with self._database.session() as session:
            known = select(ClaimRow.number).where(ClaimRow.job_id == ctx.job_id)
            claims = set(await session.scalars(known))
        broken, lines = list[Deliverable](), list[str]()
        for each in pages:
            faults, remarks = list[str](), list[str]()
            # What cannot be finished or opened now keeps nobody: the checks say so, if it is still
            # so then.
            with suppress(DobbyError):
                page = await self._deliverables.finished(each.id, each.current_version, "html")
                faults += map(no_such_source, unknown_sources(page, claims))
                look = await look_at_page(self._sandbox, page)
                faults += look.mend
                remarks += look.look_at
            if faults:
                broken.append(each)
            lines += [f"{each.filename}: MEND: {fault}" for fault in faults]
            lines += [f"{each.filename}: LOOK AT: {remark}" for remark in remarks]
        if not broken:
            return lines
        said = [_TO_MEND, *lines, _MEND]
        if told == _MOST_MENDED - 1:
            said.append(words_instead(broken))
        raise ToolFailed("\n".join(said))

    async def _times_to_mend(self, ctx: ToolContext) -> int:
        began = (
            select(RoundRow.opened_at)
            .join(JobRow, JobRow.id == RoundRow.job_id)
            .where(JobRow.id == ctx.job_id, RoundRow.number == JobRow.round)
            .scalar_subquery()
        )
        told = select(func.count()).where(
            ToolCallRow.strand_id == ctx.strand_id,
            ToolCallRow.tool == self.name,
            ToolCallRow.id != ctx.call_id,
            ToolCallRow.result.contains(_TO_MEND, autoescape=True),
            func.coalesce(ToolCallRow.started_at >= began, True),
        )
        async with self._database.session() as session:
            return await session.scalar(told) or 0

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


def no_such_source(name: str) -> str:
    return (
        f"data-c names {name}, which is no number that cite returned here, and `sources` does not "
        "have it. Record the source with cite and use its number, or take the mark away"
    )


def words_name(page: str) -> str:
    """The file that holds the words of a page, in case the page cannot be made right. Nobody
    promises one of this name, so it takes the place of no other file."""
    return safe_filename(f"{PurePosixPath(page).stem}-words.md")


def words_instead(pages: Collection[Deliverable]) -> str:
    """Without the page, its reader still has what it was to tell them."""
    named = " and ".join(words_name(each.filename) for each in pages)
    return (
        "This was the last time. If you are not sure that you can mend it, also write what it has "
        f"to say as words that stand alone, with write_deliverable as {named}. They are handed "
        "over in its place if it still fails."
    )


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
