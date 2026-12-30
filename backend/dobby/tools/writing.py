"""Making and changing deliverables. A version never changes; each edit stores another one."""

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, DeliverableVersion, Verb
from dobby.deliverables import Deliverables
from dobby.deliverables.versions import AGENT

from .base import ToolContext, ToolFailed, ToolResult
from .builtin import Arguments, BuiltIn

_NAME = Field(min_length=1, max_length=200, description="File name, such as report.md.")
_NOTE = Field(default="", max_length=500, description="What this version changes, in a few words.")


async def find_deliverable(
    deliverables: Deliverables, job_id: str, filename: str
) -> Deliverable | None:
    return named(await deliverables.of_job(job_id), filename)


def named(known: Sequence[Deliverable], filename: str) -> Deliverable | None:
    """By file name, also when the model writes it a little differently or gives a path."""
    wanted = _plain(PurePosixPath(filename.strip()).name)
    same = [each for each in known if _plain(each.filename) == wanted]
    stem = [each for each in known if _plain(PurePosixPath(each.filename).stem) == wanted]
    return next(iter(same or stem), None)


def _plain(name: str) -> str:
    """ "Bus report.md", "bus-report.md" and "bus_report.md" are the same file."""
    return re.sub(r"[\s_-]+", " ", name).casefold()


async def _existing(deliverables: Deliverables, job_id: str, filename: str) -> Deliverable:
    if found := await find_deliverable(deliverables, job_id, filename):
        return found
    names = ", ".join(each.filename for each in await deliverables.of_job(job_id)) or "none yet"
    raise ToolFailed(f"There is no deliverable called {filename}. Deliverables: {names}.")


async def _stored(
    deliverables: Deliverables, job_id: str, deliverable: Deliverable, version: DeliverableVersion
) -> ToolResult:
    now = await deliverables.of_job(job_id)
    filename = next(each.filename for each in now if each.id == deliverable.id)
    data = {
        "deliverable_id": deliverable.id,
        "filename": filename,
        "version": version.number,
    }
    text = f"Stored {filename} as version {version.number}."
    if missing := [each.filename for each in now if not each.current_version]:
        text += f" Not written yet: {', '.join(missing)}."
    return ToolResult(text, data)


def _last_own(deliverable: Deliverable) -> int | None:
    """What the agent started from. Whatever a person changed after it is merged in."""
    own = [each.number for each in deliverable.versions if each.author == AGENT]
    return max(own, default=deliverable.current_version or None)


class WriteDeliverableArguments(Arguments):
    filename: str = _NAME
    text: str = Field(min_length=1, description="The whole text, with markers such as [^c12].")
    title: str = Field(default="", max_length=200, description="For a new one: its title.")
    kind: DeliverableKind | None = Field(default=None, description="For a new one: its kind.")
    note: str = _NOTE


class WriteDeliverable(BuiltIn):
    name = "write_deliverable"
    schema = WriteDeliverableArguments
    verb = Verb.DRAFT

    def __init__(self, deliverables: Deliverables) -> None:
        self._deliverables = deliverables

    async def __call__(self, ctx: ToolContext, args: WriteDeliverableArguments) -> ToolResult:
        deliverable = await find_deliverable(self._deliverables, ctx.job_id, args.filename)
        if deliverable is None:
            title = args.title or PurePosixPath(args.filename).stem.replace("-", " ").capitalize()
            kind = args.kind or DeliverableKind.DOCUMENT
            deliverable = await self._deliverables.create(ctx.job_id, kind, title, args.filename)
        await ctx.say(f"Writing {deliverable.title}")
        version = await self._deliverables.write(
            ctx.job_id,
            deliverable.id,
            args.text.encode("utf-8", "replace"),
            note=args.note,
            base_version=_last_own(deliverable),
        )
        return await _stored(self._deliverables, ctx.job_id, deliverable, version)


class EditDeliverableArguments(Arguments):
    filename: str = _NAME
    passage: str = Field(min_length=1, description="The words to replace, copied exactly.")
    replacement: str = Field(description="What to put there. Empty removes the passage.")
    note: str = _NOTE


class EditDeliverable(BuiltIn):
    name = "edit_deliverable"
    schema = EditDeliverableArguments
    verb = Verb.DRAFT

    def __init__(self, deliverables: Deliverables) -> None:
        self._deliverables = deliverables

    async def __call__(self, ctx: ToolContext, args: EditDeliverableArguments) -> ToolResult:
        deliverable = await _existing(self._deliverables, ctx.job_id, args.filename)
        content = await self._deliverables.content(ctx.job_id, deliverable.id)
        if content.text is None:
            raise ToolFailed(
                f"{deliverable.filename} is not a text file. Change it in the workspace with "
                "run_code, then call register_file."
            )
        found = content.text.count(args.passage)
        if found == 0:
            if args.replacement and args.replacement in content.text:
                return ToolResult(f"{deliverable.filename} already reads like that.")
            raise ToolFailed(
                f"{deliverable.filename} does not contain that passage word for word. Read it "
                "again with read_file, because somebody may have changed it, and copy the passage."
            )
        if found > 1:
            raise ToolFailed(
                f"That passage occurs {found} times. Include more of the words around it."
            )
        await ctx.say(f"Revising {deliverable.title}")
        text = content.text.replace(args.passage, args.replacement)
        version = await self._deliverables.write(
            ctx.job_id,
            deliverable.id,
            text.encode("utf-8", "replace"),
            note=args.note,
            base_version=content.version,
        )
        return await _stored(self._deliverables, ctx.job_id, deliverable, version)


class RegisterFileArguments(Arguments):
    path: str = Field(min_length=1, description="File or folder in the workspace.")
    title: str = Field(default="", max_length=200, description="For a new one: its title.")
    kind: DeliverableKind | None = Field(default=None, description="For a new one: its kind.")
    note: str = _NOTE


class RegisterFile(BuiltIn):
    name = "register_file"
    schema = RegisterFileArguments
    verb = Verb.DRAFT

    def __init__(self, deliverables: Deliverables) -> None:
        self._deliverables = deliverables

    async def __call__(self, ctx: ToolContext, args: RegisterFileArguments) -> ToolResult:
        name = PurePosixPath(args.path).name
        deliverable = await find_deliverable(self._deliverables, ctx.job_id, name)
        if deliverable is None:
            deliverable = await self._planned(ctx.job_id, args.kind or _usual_kind(name))
        if deliverable is None:
            title = args.title or PurePosixPath(name).stem.replace("_", " ").replace("-", " ")
            kind = args.kind or _usual_kind(name)
            deliverable = await self._deliverables.create(ctx.job_id, kind, title, name)
        await ctx.say(f"Storing {deliverable.title}")
        version = await self._deliverables.write_from_workspace(
            ctx.job_id,
            deliverable.id,
            args.path,
            note=args.note,
            base_version=_last_own(deliverable),
        )
        return await _stored(self._deliverables, ctx.job_id, deliverable, version)

    async def _planned(self, job_id: str, kind: DeliverableKind) -> Deliverable | None:
        """The one promised file of this kind. What it is called is only known once it exists."""
        known = await self._deliverables.of_job(job_id)
        missing = [each for each in known if each.kind == kind and not each.current_version]
        return missing[0] if len(missing) == 1 else None


def _usual_kind(name: str) -> DeliverableKind:
    match PurePosixPath(name).suffix.lower():
        case ".xlsx" | ".xlsm" | ".xls" | ".ods" | ".csv" | ".tsv":
            return DeliverableKind.SPREADSHEET
        case ".pptx" | ".ppt" | ".odp":
            return DeliverableKind.SLIDES
        case ".png" | ".jpg" | ".jpeg" | ".svg" | ".webp" | ".gif" | ".mp4" | ".webm":
            return DeliverableKind.DESIGN
        case ".docx" | ".doc" | ".odt" | ".pdf" | ".md" | ".txt" | ".rtf":
            return DeliverableKind.DOCUMENT
    return DeliverableKind.SOFTWARE
