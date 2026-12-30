"""Files the person supplied and files the agent made."""

from contextlib import suppress
from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Deliverable
from dobby.core.errors import NotFound
from dobby.deliverables import Deliverables
from dobby.sandbox.errors import SandboxUnavailable
from dobby.sources.library import Sources
from dobby.sources.material_rows import Item, named
from dobby.store.session import Database

from .base import ToolContext, ToolFailed, ToolResult, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn
from .delivering import find_deliverable
from .reading import describe_source
from .workspace import Workspace, source_number, supplied_items

_LENGTH = 12_000
_LARGEST_TEXT = 2_000_000  # bytes
_MOST_FILES = 200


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
        supplied = await supplied_items(self._database, ctx.job_id)
        lines = ["Supplied by the person:"]
        lines += [file_line(item) for item in supplied] or ["- none"]
        lines += ["", "In your workspace:", *await self._workspace_files(ctx.job_id)]
        return ToolResult("\n".join(lines), {"supplied": len(supplied)})

    async def _workspace_files(self, job_id: str) -> list[str]:
        try:
            listed = await self._workspace.sandbox.list(job_id)
        except SandboxUnavailable as error:
            return [f"- could not look: {error.message}"]
        shown = [f"- {file.path} ({file.size:,} bytes)" for file in listed.files[:_MOST_FILES]]
        if len(listed.files) > _MOST_FILES or listed.truncated:
            shown.append("- and more; use run_code to look further")
        return shown or ["- empty"]


def file_line(item: Item) -> str:
    file = item.file
    note = f". {file.note}" if file.note else ""
    return f"- {item.name} ({file.media_type}, {file.size_bytes:,} bytes){note}"


class ReadFileArguments(Arguments):
    name: str = Field(
        min_length=1, description="A supplied file, a deliverable, or a path in the workspace."
    )
    start: int = Field(default=0, ge=0, description="Character to start from.")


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
        items = await supplied_items(self._database, ctx.job_id)
        found = named(items, name)
        if found is not None:
            return await self._read_supplied(ctx, found[0], args.start)
        number = source_number(name)
        if number is not None:
            with suppress(NotFound):  # then it may be a file that the agent made itself
                return await self._read_opened(ctx, number, args.start)
        deliverable = await find_deliverable(self._deliverables, ctx.job_id, name)
        if deliverable is not None and deliverable.current_version:
            return await self._read_deliverable(ctx, deliverable, args.start)
        return await self._read_workspace(ctx, name, args.start, [item.name for item in items])

    async def _read_supplied(self, ctx: ToolContext, item: Item, start: int) -> ToolResult:
        await ctx.say(f"Reading {item.name}")
        opened = await self._sources.add_file(
            ctx.job_id, item.file.id, limits=ctx.limits, epoch=ctx.epoch
        )
        if opened.source is None:
            raise ToolFailed(f"{item.name} has no text to read. {opened.message}")
        return await self._read_opened(ctx, opened.source.number, start)

    async def _read_opened(self, ctx: ToolContext, number: int, start: int) -> ToolResult:
        """Something that is a source already. It is in the workspace only once a program ran."""
        part = await self._sources.read(ctx.job_id, number, start=start, length=_LENGTH)
        source = part.source
        lines = [describe_source(source)]
        if part.start == 0 and len(part.sections) > 1:
            lines.append(f"Parts: {'; '.join(part.sections[:40])}.")
        lines.append(outside(f"source {source.number}", part.text))
        if part.more:
            lines.append(
                f"Characters {part.start} to {part.end} of {source.size_chars}. Continue with "
                f"read_source, source {source.number}, start {part.end}, or use find."
            )
        data = {"source": source.number, "source_id": source.id, "title": source.title}
        return ToolResult("\n".join(lines), data)

    async def _read_deliverable(
        self, ctx: ToolContext, deliverable: Deliverable, start: int
    ) -> ToolResult:
        """What the reader will get, also when a person has changed it since."""
        await ctx.say(f"Reading {deliverable.title} through")
        text = await self._deliverables.text(ctx.job_id, deliverable.id)
        head = f"{deliverable.filename}, version {deliverable.current_version}, by "
        head += deliverable.versions[-1].author if deliverable.versions else "agent"
        data = {"deliverable_id": deliverable.id, "version": deliverable.current_version}
        return ToolResult(f"{head}:\n{_part(text, start)}", data)

    async def _read_workspace(
        self, ctx: ToolContext, path: str, start: int, supplied: list[str]
    ) -> ToolResult:
        await ctx.say(f"Reading {PurePosixPath(path).name}")
        data = await self._workspace.sandbox.get(ctx.job_id, path, max_bytes=_LARGEST_TEXT)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ToolFailed(
                f"{path} is not a text file. Open it with run_code, for example with openpyxl for "
                f"a workbook. Supplied files: {', '.join(supplied) or 'none'}."
            ) from error
        return ToolResult(f"{path}\n{outside(path, _part(text, start))}", {"path": path})


def _part(text: str, start: int) -> str:
    part = text[start : start + _LENGTH]
    end = start + len(part)
    if start == 0 and end == len(text):
        return part
    return f"{part}\n[Characters {start} to {end} of {len(text)}.]"
