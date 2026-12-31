"""Seeing a fault before anybody repairs it."""

from collections.abc import Collection, Sequence
from dataclasses import replace
from pathlib import PurePosixPath

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import MaterialUse, Verb
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.sandbox.client import Sandbox
from dobby.sandbox.models import ExecResult
from dobby.sources.library import Sources
from dobby.sources.material_rows import Item, named
from dobby.sources.quotable import why_not_read
from dobby.sources.traces import Trace
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, MaterialPartRow, ReproductionRow

from .attempts import attempt, home_of, reports, target_of, traces_about
from .base import ToolContext, ToolFailed, ToolResult, middle_out, outside
from .builtin import Arguments, BuiltIn
from .failures import Failure, called_wrongly, failure_of, is_same
from .workcopy import SUPPLIED, WORK
from .workspace import given_items

PROGRAM = "program"  # how a part of the material was read
_MOST_FILES = 10
_MOST_OUTPUT_KEPT = 20_000  # characters


class AddedFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=300)
    text: str = Field(max_length=200_000)


class ReproduceArguments(Arguments):
    item: str = Field(min_length=1, description='What has the fault, by its letter: "A".')
    command: str = Field(
        min_length=1, max_length=2_000, description='Shell command: "python -m pytest test_x.py".'
    )
    files: list[AddedFile] = Field(
        default=[], max_length=_MOST_FILES, description="Tests to add, for the command to run."
    )
    expect: str = Field(
        default="", max_length=300, description="Words of the failure that were reported."
    )


class Reproduce(BuiltIn):
    """The run is recorded with its command and test, and the check of the repair runs them again
    on both versions."""

    name = "reproduce"
    schema = ReproduceArguments
    verb = Verb.INSPECT

    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        sandbox: Sandbox,
        sources: Sources,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._sandbox = sandbox
        self._sources = sources

    def available(self, ctx: ToolContext) -> bool:
        return ctx.to_change and super().available(ctx)

    async def __call__(self, ctx: ToolContext, args: ReproduceArguments) -> ToolResult:
        async with self._database.session() as session:
            items = await given_items(session, ctx)
            written = await reports(session, ctx.job_id)
        item = _wanted(items, args.item)
        folder, paths = await home_of(self._blobs, item)
        files = [{"path": _path(file.path, paths), "text": file.text} for file in args.files]
        await ctx.say(f"Trying to see the fault in {item.name}")
        await self._count_as_read(ctx, items)
        result = await attempt(
            self._sandbox,
            self._blobs,
            f"reproduce-{ctx.call_id}",
            items,
            folder,
            args.command,
            files,
        )
        target = target_of(item, items, paths, files)
        reported = await traces_about(self._blobs, written, items, target)
        failure = failure_of(result, target, reported)
        same = failure is not None and any(is_same(failure, one, target) for one in reported)
        misled = ""
        if failure and not same:
            others = {each.name for each in items if each.letter != item.letter}
            misled = called_wrongly(failure, args.command, _printed(result), others)
            failure = replace(failure, why_not=misled or failure.why_not)
        says_so = not args.expect or args.expect.casefold() in _printed(result).casefold()
        fits = same or not reported or (failure is not None and failure.own_assertion)
        counts = failure is not None and not failure.why_not and fits and (same or says_so)
        await self._record(ctx, item, args.command, files, result, failure, counts=counts)
        said = _said(failure, reported, args.expect, same=same, counts=counts)
        if misled:
            up = "../" * len(PurePosixPath(folder).parts)
            said = (
                f"This does not show the fault: {misled}. It runs beside what is to be changed. "
                f"The other files of the person are in {up}{SUPPLIED}/."
            )
        data = {"failed": counts, "exit_code": result.exit_code}
        output = outside("the program", middle_out(_printed(result)))
        return ToolResult(f"{said}\nOutput:\n{output}", data)

    async def _count_as_read(self, ctx: ToolContext, items: Sequence[Item]) -> None:
        """The program under test may read all of it, and the agent reads what that prints."""
        readable = [item for item in items if not why_not_read(item.row)]
        private = any(item.file.private for item in readable)
        await self._sources.mark_read(ctx.job_id, private=private, untrusted=True, epoch=ctx.epoch)

    async def _record(
        self,
        ctx: ToolContext,
        item: Item,
        command: str,
        files: list[dict[str, str]],
        result: ExecResult,
        failure: Failure | None,
        *,
        counts: bool,
    ) -> None:
        found = failure or Failure()
        id_, now = ctx.record_id("rep"), self._clock.now()
        async with self._database.session() as session:
            await _still_ours(session, ctx)
            if await session.get(ReproductionRow, id_) is not None:
                return  # this call was run again after an interruption
            session.add(
                ReproductionRow(
                    id=id_,
                    job_id=ctx.job_id,
                    file_id=item.file.id,
                    command=command,
                    files=files,
                    failed=counts,
                    exception=found.exception,
                    message=found.message or found.why_not,
                    place=found.place,
                    output=_printed(result)[-_MOST_OUTPUT_KEPT:].replace("\0", ""),
                    own_assertion=found.own_assertion,
                    created_at=now,
                )
            )
            session.add(
                MaterialPartRow(
                    job_id=ctx.job_id,
                    file_id=item.file.id,
                    start=0,
                    end=0,
                    how=PROGRAM,
                    strand_id=ctx.strand_id,
                    at=now,
                )
            )
            data = {"reproduction_id": id_, "failed": counts}
            await self._events.append(session, ctx.job_id, "reproduced", data)


async def _still_ours(session: AsyncSession, ctx: ToolContext) -> None:
    job = await session.get_one(JobRow, ctx.job_id, with_for_update={"key_share": True})
    if ctx.epoch is not None and job.epoch != ctx.epoch:
        raise Conflict("Another worker has taken this job over, so nothing was written.")


def _wanted(items: Sequence[Item], name: str) -> Item:
    changeable = [each for each in items if each.use == MaterialUse.CHANGE]
    found = named(changeable, name.removeprefix("./").removeprefix(f"{WORK}/"))
    if found is None:
        letters = ", ".join(f"{each.letter} ({each.name})" for each in changeable) or "none"
        raise ToolFailed(f"Only what is to be changed can be reproduced on. That is: {letters}.")
    return found[0]


def _path(written: str, paths: Collection[str]) -> str:
    path = PurePosixPath(written)
    if path.is_absolute() or ".." in path.parts or not path.name:
        raise ToolFailed(f"“{written}” is no path inside the project. Write “tests/test_x.py”.")
    if str(path) in paths:
        raise ToolFailed(
            f"{path} is a file of the person, and the fault has to show in it as it is. Give your "
            "test a name of its own."
        )
    return str(path)


def _printed(result: ExecResult) -> str:
    return "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())


def _said(
    failure: Failure | None, reported: Sequence[Trace], expect: str, *, same: bool, counts: bool
) -> str:
    if failure is None:
        return "It ran without a failure, so this does not show the fault. Try what was reported."
    if failure.needs:
        return (
            f"It could not run: {failure.why_not}. Repair the cause all the same, register the "
            "changed file, and say that the repair was not run. Never say that a test passed."
        )
    if failure.why_not:
        return (
            f"This does not show the fault: {failure.why_not}. A test may only use what is in the "
            "version that was given."
        )
    words = failure.words()
    if same:
        return f"It failed as reported: {words}."
    if not counts and reported:
        trace = reported[-1]
        frame = trace.own_frames[-1]
        name = PurePosixPath(frame.file.replace("\\", "/")).name
        return (
            f"It failed, but not as reported: {words}. The report says {trace.exception} in "
            f"{name}, line {frame.line}. Reproduce that before you change anything."
        )
    if not counts:
        return f"It failed, but “{expect}” is not in what it printed: {words}."
    if failure.own_assertion:
        return f"The test fails on the version that was given: {failure.message or words}."
    if failure.exception:
        return f"It failed: {words}. Compare that with what was reported."
    return f"It failed, with {words} and no trace. Compare that with what was reported."
