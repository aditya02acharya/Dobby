"""Writing and changing deliverables that are text. A version never changes; each edit stores
another one."""

from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, Verb
from dobby.deliverables import Deliverables

from .base import ToolContext, ToolFailed, ToolResult
from .builtin import Arguments, BuiltIn
from .delivering import NOTE, find_deliverable, last_own, promised, stored

_NAME = Field(min_length=1, max_length=200, description="File name, such as report.md.")
_USUAL = DeliverableKind.DOCUMENT


async def _existing(deliverables: Deliverables, job_id: str, filename: str) -> Deliverable:
    if found := await find_deliverable(deliverables, job_id, filename):
        return found
    names = ", ".join(each.filename for each in await deliverables.of_job(job_id)) or "none yet"
    raise ToolFailed(f"There is no deliverable called {filename}. Deliverables: {names}.")


class WriteDeliverableArguments(Arguments):
    filename: str = _NAME
    text: str = Field(min_length=1, description="The whole text, with markers such as [^c12].")
    title: str = Field(default="", max_length=200, description="For a new one: its title.")
    kind: DeliverableKind | None = Field(default=None, description="For a new one: its kind.")
    note: str = NOTE


class WriteDeliverable(BuiltIn):
    name = "write_deliverable"
    schema = WriteDeliverableArguments
    verb = Verb.DRAFT

    def __init__(self, deliverables: Deliverables) -> None:
        self._deliverables = deliverables

    async def __call__(self, ctx: ToolContext, args: WriteDeliverableArguments) -> ToolResult:
        deliverable = await find_deliverable(self._deliverables, ctx.job_id, args.filename)
        filename = ""
        if deliverable is None:
            filename = args.filename
            deliverable = await promised(
                self._deliverables, ctx.job_id, args.kind, filename, usual=_USUAL
            )
        if deliverable is None:
            kind = args.kind or _USUAL
            title = args.title or PurePosixPath(args.filename).stem.replace("-", " ").capitalize()
            deliverable = await self._deliverables.create(ctx.job_id, kind, title, args.filename)
        await ctx.say(f"Writing {deliverable.title}")
        version = await self._deliverables.write(
            ctx.job_id,
            deliverable.id,
            args.text.encode("utf-8", "replace"),
            note=args.note,
            base_version=last_own(deliverable),
            filename=filename,
        )
        return await stored(self._deliverables, ctx.job_id, deliverable, version)


class EditDeliverableArguments(Arguments):
    filename: str = _NAME
    passage: str = Field(min_length=1, description="The words to replace, copied exactly.")
    replacement: str = Field(description="What to put there. Empty removes the passage.")
    note: str = NOTE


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
        return await stored(self._deliverables, ctx.job_id, deliverable, version)
