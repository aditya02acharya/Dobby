"""Handing over a file or folder that a program made in the workspace."""

from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import DeliverableKind, Verb
from dobby.deliverables import Deliverables

from .base import ToolContext, ToolResult
from .builtin import Arguments, BuiltIn
from .delivering import NOTE, find_deliverable, last_own, promised, stored


class RegisterFileArguments(Arguments):
    path: str = Field(min_length=1, description="File or folder in the workspace.")
    title: str = Field(default="", max_length=200, description="For a new one: its title.")
    kind: DeliverableKind | None = Field(default=None, description="For a new one: its kind.")
    note: str = NOTE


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
            deliverable = await promised(
                self._deliverables, ctx.job_id, args.kind, name, usual=_usual_kind(name)
            )
        if deliverable is None:
            kind = args.kind or _usual_kind(name)
            title = args.title or PurePosixPath(name).stem.replace("_", " ").replace("-", " ")
            deliverable = await self._deliverables.create(ctx.job_id, kind, title, name)
        await ctx.say(f"Storing {deliverable.title}")
        version = await self._deliverables.write_from_workspace(
            ctx.job_id,
            deliverable.id,
            args.path,
            note=args.note,
            base_version=last_own(deliverable),
        )
        return await stored(self._deliverables, ctx.job_id, deliverable, version)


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
