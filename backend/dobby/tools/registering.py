"""Handing over a file or folder that a program made in the workspace."""

from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Literal

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, JobMode, Used, Verb, WantedKind
from dobby.core.office import DECKS, WORD_FILES
from dobby.deliverables.formats import MARKDOWN, WEB_PAGES, ending
from dobby.deliverables.service import Deliverables
from dobby.sandbox.errors import SandboxRefused
from dobby.sources.material_rows import Item, named
from dobby.sources.quotable import why_not_read
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import JobRow

from .attempts import home_of
from .base import ToolContext, ToolFailed, ToolResult
from .builtin import Arguments, BuiltIn
from .delivering import NOTE, last_own, promised, stored
from .delivering import named as named_among
from .workcopy import WORK, WorkCopies, copy_path
from .workspace import given_items

_SAY_IT_THERE = (
    "`beside` was left out: what a text or a page can say stands in it, in a page in its <aside>."
)


class RegisterFileArguments(Arguments):
    path: str = Field(min_length=1, description="In the workspace.")
    title: str = Field(default="", max_length=200, description="Of a new one.")
    kind: WantedKind | None = Field(default=None, description="Of a new one.")
    changes: str = Field(
        default="", max_length=20, description="Letter of the given file it is a changed copy of."
    )
    same_as: str = Field(default="", description="The file it is another form of.")
    used: Literal["here", "paper", "elsewhere"] | None = Field(
        default=None, description="If not where it was promised for."
    )
    beside: str = Field(
        default="",
        max_length=300,
        description="Only what they must know and it cannot say.",
    )
    note: str = NOTE


@dataclass(frozen=True)
class _Copy:
    """A path that holds the changed copy of something the person gave."""

    item: Item
    path: str


class RegisterFile(BuiltIn):
    name = "register_file"
    schema = RegisterFileArguments
    verb = Verb.DRAFT

    def __init__(
        self, database: Database, blobs: Blobs, deliverables: Deliverables, copies: WorkCopies
    ) -> None:
        self._database = database
        self._blobs = blobs
        self._deliverables = deliverables
        self._copies = copies

    async def __call__(self, ctx: ToolContext, args: RegisterFileArguments) -> ToolResult:
        path = str(PurePosixPath(args.path.strip()))
        other = await self._other_form(ctx.job_id, args.same_as) if args.same_as else None
        in_work = path.startswith(f"{WORK}/")
        # The sandbox may have forgotten it, and what comes back without its changes must not pass
        # for the repaired version.
        if in_work and (problem := await self._copies.ensure(ctx.job_id)):
            raise ToolFailed(f"Nothing was handed over. {problem}")
        async with self._database.session() as session:
            items = await given_items(session, ctx, also_replaced=True)
        copy = await self._copy(items, args.changes, path)
        name = copy.item.name if copy and _is_named_like(copy) else PurePosixPath(path).name
        says_it_itself = ending(name) in MARKDOWN | WEB_PAGES | {".txt"}
        deliverable = await self._deliverable(ctx.job_id, args, name, copy, other)
        if copy is None and deliverable.base:
            readable = {each.letter for each in items if not why_not_read(each.row)}
            if deliverable.base in readable:
                copy = await self._copy(items, deliverable.base, path)
        elif copy and deliverable.base != copy.item.letter:
            await self._deliverables.promise(
                ctx.job_id, deliverable.id, base_file_id=copy.item.file.id
            )
        await ctx.say(f"Storing {deliverable.title}")
        if copy:
            await self._copies.keep_line_ends(ctx.job_id, copy.item, copy.path)
        version = await self._deliverables.write_from_workspace(
            ctx.job_id,
            deliverable.id,
            copy.path if copy else path,
            note=args.note,
            base_version=last_own(deliverable),
            copy_of=copy.item.name if copy else "",
        )
        if other:
            await self._deliverables.same(ctx.job_id, deliverable.id, other.id)
        beside = "" if says_it_itself else " ".join(args.beside.split())
        used = Used(args.used or deliverable.used)
        if (used, beside) != (deliverable.used, deliverable.beside):
            await self._deliverables.promise(ctx.job_id, deliverable.id, used=used, beside=beside)
        if in_work:
            # A worker that stopped before it could: what was handed over is what comes back.
            with suppress(SandboxRefused):
                await self._copies.keep(ctx.job_id, [path], epoch=ctx.epoch)
        result = await stored(self._deliverables, ctx.job_id, deliverable, version)
        if args.beside and says_it_itself:
            return replace(result, text=f"{result.text} {_SAY_IT_THERE}")
        return result

    async def _other_form(self, job_id: str, filename: str) -> Deliverable:
        known = await self._deliverables.of_job(job_id)
        if found := named_among(known, filename):
            return found
        names = ", ".join(each.filename for each in known) or "none yet"
        raise ToolFailed(
            f"Nothing was handed over. `same_as` names a file that is registered already: {names}."
        )

    async def _copy(self, items: Sequence[Item], letter: str, path: str) -> _Copy | None:
        """What it is a changed copy of: what the agent says, or what lies in that place."""
        if letter:
            found = named([each for each in items if not why_not_read(each.row)], letter)
            if found is None:
                raise ToolFailed(
                    f"There is no {letter} that could have been changed. `changes` is the letter "
                    "of what the person gave: see list_files."
                )
            candidates = [found[0]]
        else:
            candidates = [each for each in items if path.startswith(copy_path(each))]
        for item in candidates:
            place = copy_path(item)
            home = (await home_of(self._blobs, item))[0] if item.is_archive else place
            if path in (place, home):
                return _Copy(item, place)
            if letter and item.is_archive and not path.lower().endswith(".zip"):
                raise ToolFailed(
                    f"A changed project is handed over from its copy in {place}, or nobody could "
                    f"tell what changed. Make the changes there and register {place}."
                )
        return _Copy(candidates[0], path) if letter else None

    async def _deliverable(
        self,
        job_id: str,
        args: RegisterFileArguments,
        name: str,
        copy: _Copy | None,
        other: Deliverable | None,
    ) -> Deliverable:
        known = await self._deliverables.of_job(job_id)
        if copy:
            # The same thing may be wanted in two versions, each under a name of its own.
            of_it = [each for each in known if each.base == copy.item.letter]
            if found := named_among(of_it, name):
                return found
            if len(empty := [each for each in of_it if not each.current_version]) == 1:
                return empty[0]
        usual = _usual_kind(name)
        wanted = args.kind
        if other and not wanted:  # it is no file of its own, and keeps no promise
            title = args.title or other.title
            return named_among(known, name) or await self._deliverables.create(
                job_id, other.kind, title, name
            )
        if (wanted or usual) == DeliverableKind.DESIGN and await self._is_one_answer(job_id):
            wanted = DeliverableKind.ANSWER  # "Draw me an owl": the picture is what was promised
        deliverable = named_among(known, name) or await promised(
            self._deliverables, job_id, wanted, name, usual=usual
        )
        if deliverable is None:
            kind = args.kind or usual
            title = args.title or PurePosixPath(name).stem.replace("_", " ").replace("-", " ")
            deliverable = await self._deliverables.create(job_id, kind, title, name)
        return deliverable

    async def _is_one_answer(self, job_id: str) -> bool:
        async with self._database.session() as session:
            return (await session.get_one(JobRow, job_id)).mode == JobMode.DIRECT


def _is_named_like(copy: _Copy) -> bool:
    return copy.path == copy_path(copy.item)


def _usual_kind(name: str) -> DeliverableKind:
    suffix = PurePosixPath(name).suffix.lower()
    if suffix in DECKS | WORD_FILES:
        return DeliverableKind.SLIDES if suffix in DECKS else DeliverableKind.DOCUMENT
    match suffix:
        case ".xlsx" | ".xlsm" | ".xls" | ".ods" | ".csv" | ".tsv":
            return DeliverableKind.SPREADSHEET
        case ".ppt" | ".odp":
            return DeliverableKind.SLIDES
        case ".png" | ".jpg" | ".jpeg" | ".svg" | ".webp" | ".gif" | ".mp4" | ".webm":
            return DeliverableKind.DESIGN
        case ".doc" | ".odt" | ".pdf" | ".md" | ".txt" | ".rtf" | ".html" | ".htm":
            return DeliverableKind.DOCUMENT
    return DeliverableKind.SOFTWARE
