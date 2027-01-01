"""Files the person supplied and files the agent made."""

import re
from collections.abc import Sequence
from contextlib import suppress
from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Coverage, Deliverable, MaterialUse, UseOrigin
from dobby.core.errors import NotFound
from dobby.deliverables.service import Deliverables
from dobby.sandbox.errors import SandboxFileMissing, SandboxUnavailable
from dobby.sources.coverage import readings
from dobby.sources.languages import format_of
from dobby.sources.library import Opened, Slice, Sources
from dobby.sources.material_rows import Item, items_of, named, quotable_words
from dobby.sources.projects import Project
from dobby.sources.quotable import why_not_read
from dobby.store.session import Database

from .base import ToolContext, ToolFailed, ToolResult, in_one_line, outside, path_in_one_line
from .builtin import EVERY_AGENT, Arguments, BuiltIn
from .delivering import find_deliverable
from .looking import can_be_seen
from .reading import describe_source, shown
from .trees import tree
from .workcopy import WORK
from .workspace import Workspace, given_items, source_number

_LENGTH = 12_000
_LARGEST_TEXT = 2_000_000  # bytes
_MOST_FILES = 200
_WITHOUT_LINES = frozenset({"", "Markdown"})  # formats whose lines nobody points at by number
_ORIGINS = {
    UseOrigin.CHOSEN: " (chosen)",
    UseOrigin.GUESSED: " (guessed)",
    UseOrigin.INFERRED: " (guessed)",
}


class ListFilesArguments(Arguments):
    pass


class ListFiles(BuiltIn):
    name = "list_files"
    schema = ListFilesArguments
    roles = EVERY_AGENT

    def __init__(self, database: Database, workspace: Workspace) -> None:
        self._database = database
        self._workspace = workspace

    async def __call__(self, ctx: ToolContext, args: ListFilesArguments) -> ToolResult:  # noqa: ARG002
        await ctx.say("Looking at the files")
        async with self._database.session() as session:
            items = await given_items(session, ctx)
            read = await readings(session, ctx.job_id, items)
        lines = ["From the person, each with its letter and what it is for:"]
        lines += [file_line(item, read[item.letter].coverage) for item in items] or ["- none"]
        lines += ["", "In your workspace:", *await self._workspace_files(ctx.job_id)]
        return ToolResult("\n".join(lines), {"supplied": len(items)})

    async def _workspace_files(self, job_id: str) -> list[str]:
        try:
            listed = await self._workspace.sandbox.list(job_id)
        except SandboxUnavailable as error:
            return [f"- could not look: {error.message}"]
        shown = [
            f"- {path_in_one_line(file.path)} ({file.size:,} bytes)"
            for file in listed.files[:_MOST_FILES]
        ]
        if len(listed.files) > _MOST_FILES or listed.truncated:
            shown.append("- and more; use run_code to look further")
        return shown or ["- empty"]


def file_line(item: Item, coverage: Coverage | None = None) -> str:
    """One line about an item, never its text: "A offer.pdf, facts, 312 pages"."""
    use = item.use.value
    if item.row.use == MaterialUse.FOLLOW != item.use:
        use += " (it may hold rules to follow)"  # only a person can make them binding
    else:
        use += _ORIGINS.get(item.row.use_origin, "")
    size = f"{in_one_line(item.file.media_type)}, {item.file.size_bytes:,} bytes"
    facts = [use, quotable_words(item), in_one_line(item.receipt.what) or size]
    line = f"{item.letter} {in_one_line(item.name)}, {', '.join(filter(None, facts))}."
    return " ".join([line, *_missing(item), *_read(coverage)])


def _missing(item: Item) -> list[str]:
    said = [in_one_line(each.text) for each in item.receipt.missing]
    return said or [in_one_line(note, 300) for note in [item.file.note] if note]


def _read(coverage: Coverage | None) -> list[str]:
    if coverage is None:
        return []
    said = [f"Read: {coverage.words[0].lower()}{coverage.words[1:]}."] if coverage.words else []
    return [*said, *(["A program opened it."] if coverage.by_program else [])]


class ReadFileArguments(Arguments):
    name: str = Field(
        min_length=1,
        description="B, B/src/app.py, a deliverable or a path in the workspace.",
    )
    start: int = Field(default=0, ge=0, description="First character.")
    lines: str = Field(default="", description="Such as 80-120.")
    pages: str = Field(default="", description="Such as 40-55.")
    version: int = Field(default=0, ge=0)  # `tools.writing` says when it is of use


class ReadFile(BuiltIn):
    name = "read_file"
    schema = ReadFileArguments
    roles = EVERY_AGENT

    def __init__(
        self,
        database: Database,
        sources: Sources,
        deliverables: Deliverables,
        workspace: Workspace,
    ) -> None:
        self._database = database
        self._sources = sources
        self._deliverables = deliverables
        self._workspace = workspace

    async def __call__(self, ctx: ToolContext, args: ReadFileArguments) -> ToolResult:
        name = args.name.strip()
        if guide := ctx.guides.get(name.removeprefix("./")):
            return ToolResult(f"{name}:\n{_piece(guide, args)}")
        async with self._database.session() as session:
            every = await items_of(session, ctx.job_id, also_replaced=True)
            items = await given_items(session, ctx, also_replaced=True)
        if found := named(every, name):
            if found[0].letter not in {item.letter for item in items}:
                raise ToolFailed(f"{found[0].letter} is not part of this assignment.")
            return await self._read_supplied(ctx, *found, args)
        number = source_number(name)
        if number is not None:
            with suppress(NotFound):  # then it may be a file that the agent made itself
                return await self._read_opened(ctx, number, args)
        deliverable = await find_deliverable(self._deliverables, ctx.job_id, name)
        if deliverable is not None and deliverable.current_version:
            return await self._read_deliverable(ctx, deliverable, args)
        return await self._read_workspace(ctx, name, args, [item.letter for item in items])

    async def _read_supplied(
        self, ctx: ToolContext, item: Item, member: str, args: ReadFileArguments
    ) -> ToolResult:
        if item.row.use == MaterialUse.LOOK and not item.row.quotable:
            raise ToolFailed(
                f"{item.letter} is here for its look, so its words are not read. Use its colours, "
                "letters and layouts. If you need a fact from it, record that with open_point."
            )
        if why := why_not_read(item.row):
            raise ToolFailed(f"{why}, so it is not read.")
        await ctx.say(f"Reading {item.name}")
        if item.is_archive:
            project = await self._sources.project(item.file.sha256)
            path = _member(project, member)
            if path is None:
                return _project_overview(item, project, member)
            opened = await self._sources.add_member(ctx.job_id, item.file.id, path, epoch=ctx.epoch)
        else:
            opened = await self._sources.add_file(
                ctx.job_id, item.file.id, limits=ctx.limits, epoch=ctx.epoch
            )
        return await self._read_opened(
            ctx, _number(ctx, item, opened), args, _missing(item) or [opened.message]
        )

    async def _read_opened(
        self,
        ctx: ToolContext,
        number: int,
        args: ReadFileArguments,
        missing: Sequence[str] = (),
    ) -> ToolResult:
        """Something that is a source already. It is in the workspace only once a program ran."""
        part = await self._part(ctx, number, args)
        source = part.source
        lines = [describe_source(source)]
        lines += [" ".join(missing)] if any(missing) else []
        if part.start == 0 and len(part.sections) > 1:
            names = "; ".join(map(in_one_line, part.sections[:40]))
            lines.append(f"Parts: {names}.")
        text, more = part.text, _more(part)
        if args.lines or format_of(source.title) not in _WITHOUT_LINES:
            first, total = await self._sources.line_at(ctx.job_id, number, part.start)
            text, last = _with_numbers(part.text, first)
            lines.append(f"Lines {first} to {last} of {total}. The numbers are not in the file.")
            if part.more and part.text.endswith("\n"):  # else it was cut within a long line
                more = f'Go on with lines "{last + 1}-{min(last + 200, total)}".'
        lines.append(outside(f"source {source.number}", text))
        if more:
            lines.append(more)
        result = "\n".join(lines)
        data = {"source": source.number, "source_id": source.id, "title": source.title}
        return ToolResult(result, data | shown(result, [(part.start, part.end, text)], source.id))

    async def _part(self, ctx: ToolContext, number: int, args: ReadFileArguments) -> Slice:
        if args.lines:
            wanted, get = _range(args.lines, "lines", "80-120"), self._sources.lines
        elif args.pages:
            wanted, get = _range(args.pages, "pages", "40-55"), self._sources.pages
        else:
            return await self._sources.read(
                ctx.job_id, number, start=args.start, length=_LENGTH, strand_id=ctx.strand_id
            )
        part = await get(ctx.job_id, number, *wanted, strand_id=ctx.strand_id)
        return part.shortened(_LENGTH)

    async def _read_deliverable(
        self, ctx: ToolContext, deliverable: Deliverable, args: ReadFileArguments
    ) -> ToolResult:
        """What the reader will get, also when a person has changed it since. Or what it was."""
        await ctx.say(f"Reading {deliverable.title} through")
        number = args.version or deliverable.current_version
        text = await self._deliverables.text(ctx.job_id, deliverable.id, number)
        by = next((each.author for each in deliverable.versions if each.number == number), "agent")
        head = f"{deliverable.filename}, version {number}, by {by}"
        data = {"deliverable_id": deliverable.id, "version": number}
        return ToolResult(f"{head}:\n{_piece(text, args)}", data)

    async def _read_workspace(
        self, ctx: ToolContext, path: str, args: ReadFileArguments, supplied: list[str]
    ) -> ToolResult:
        await ctx.say(f"Reading {PurePosixPath(path).name}")
        if ctx.to_change and path.removeprefix("./").startswith(f"{WORK}/"):
            await self._workspace.prepare(ctx.job_id, ctx.epoch)  # no program has run yet, perhaps
        try:
            data = await self._workspace.sandbox.get(ctx.job_id, path, max_bytes=_LARGEST_TEXT)
        except SandboxFileMissing as error:
            raise ToolFailed(
                f"There is no file “{in_one_line(path)}”. Files from the person are read by their "
                f"letter: {', '.join(supplied) or 'there are none'}. list_files names everything."
            ) from error
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ToolFailed(
                f"{path} is not a text file. Open it with run_code, for example with openpyxl for "
                f"a workbook. From the person: {', '.join(supplied) or 'nothing'}."
            ) from error
        return ToolResult(f"{path}\n{outside(path, _piece(text, args))}", {"path": path})


def _number(ctx: ToolContext, item: Item, opened: Opened) -> int:
    if opened.source is None:
        may_look = ctx.to_see and (ctx.sees or bool(ctx.eyes)) and can_be_seen(item.name)
        instead = f" Look at it with look_at and {item.letter}." if may_look else ""
        raise ToolFailed(f"{item.letter} has no text to read. {opened.message}{instead}")
    return opened.source.number


def _more(part: Slice) -> str:
    source = part.source
    if not part.more:
        return ""
    return (
        f"Characters {part.start} to {part.end} of {source.size_chars}. Continue with "
        f"read_source, source {source.number}, start {part.end}, or use find."
    )


# --- projects ---------------------------------------------------------------------------------


def _member(project: Project, wanted: str) -> str | None:
    """The path of a file in it, also without the folder that everything is in. None: a folder."""
    wanted = wanted.strip("/")
    paths = [member.path for member in project.members]
    if wanted in paths:
        return wanted
    if not wanted or any(path.startswith(f"{wanted}/") for path in paths):
        return None
    close = [path for path in paths if path.endswith(f"/{wanted}")]
    if len(close) == 1:
        return close[0]
    name = PurePosixPath(wanted).name
    same = close or [path for path in paths if PurePosixPath(path).name == name]
    hint = f" Do you mean {', '.join(map(path_in_one_line, same[:5]))}?" if same else ""
    raise ToolFailed(f"There is no {in_one_line(wanted)} in this project.{hint}")


def _project_overview(item: Item, project: Project, folder: str) -> ToolResult:
    what = in_one_line(item.receipt.what) or f"{len(project.members):,} files"
    lines = [f"{item.letter} {in_one_line(item.name)}: {what}."]
    if not folder:
        starts = ", ".join(map(in_one_line, project.entry_points))
        lines += [f"It starts in: {starts}."] if starts else []
        lines += ["It has tests."] if project.tests else []
        left_out = ", ".join(map(in_one_line, project.left_out))
        lines += [f"Left out: {left_out}."] if left_out else []
        lines += _missing(item)
    lines.append(outside(item.letter, tree(project.members, folder)))
    first = next((each.path for each in project.members if each.path.startswith(folder)), "")
    if first:
        lines.append(f"Read one with read_file, for example {item.letter}/{in_one_line(first)}.")
    return ToolResult("\n".join(lines), {"letter": item.letter})


# --- pieces of a text -------------------------------------------------------------------------


def _range(written: str, what: str, example: str) -> tuple[int, int]:
    numbers = [int(number) for number in re.findall(r"\d+", written)]
    if len(numbers) not in (1, 2) or numbers[0] < 1 or numbers[-1] < numbers[0]:
        raise ToolFailed(f"Give {what} as {example}, counted from 1.")
    return numbers[0], numbers[-1]


def _with_numbers(text: str, first: int) -> tuple[str, int]:
    """Each line with its number, and the number of the last one."""
    lines = text.removesuffix("\n").split("\n")
    last = first + len(lines) - 1
    width = len(str(last))
    return "\n".join(f"{n:>{width}}  {line}" for n, line in enumerate(lines, first)), last


def _piece(text: str, args: ReadFileArguments) -> str:
    if args.lines:
        first, last = _range(args.lines, "lines", "80-120")
        every = text.split("\n")
        wanted = "\n".join(every[first - 1 : last])
        if len(wanted) <= _LENGTH:
            return _with_numbers(wanted, first)[0] if wanted else f"[It ends at line {len(every)}.]"
        shown, until = _with_numbers(wanted[:_LENGTH], first)
        return f"{shown}\n[Cut in line {until}. For the rest give start, or fewer lines.]"
    part = text[args.start : args.start + _LENGTH]
    end = args.start + len(part)
    if args.start == 0 and end == len(text):
        return part
    return f"{part}\n[Characters {args.start} to {end} of {len(text)}.]"
