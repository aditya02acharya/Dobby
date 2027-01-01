"""Writing and changing deliverables that are text. A version never changes; each edit stores
another one."""

import asyncio
from dataclasses import replace
from pathlib import PurePosixPath

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, MaterialUse, Verb, WantedKind
from dobby.core.office import DECKS
from dobby.deliverables.formats import WEB_PAGES, ending
from dobby.deliverables.looks.service import Looks
from dobby.deliverables.passages import changed_paragraphs, missing
from dobby.deliverables.service import Deliverables
from dobby.sources.material_rows import Item
from dobby.store.session import Database

from .base import ToolContext, ToolFailed, ToolResult, in_one_line
from .builtin import Arguments, BuiltIn
from .delivering import NOTE, find_deliverable, last_own, promised, stored
from .finishing import words_name
from .workspace import given_items

_NAME = Field(min_length=1, max_length=200, description="File name, such as report.md.")
_USUAL = DeliverableKind.DOCUMENT
_MOST_NAMED = 5  # sentences or paragraphs


async def _existing(deliverables: Deliverables, job_id: str, filename: str) -> Deliverable:
    if found := await find_deliverable(deliverables, job_id, filename):
        return found
    names = ", ".join(each.filename for each in await deliverables.of_job(job_id)) or "none yet"
    raise ToolFailed(f"There is no deliverable called {filename}. Deliverables: {names}.")


class WriteDeliverableArguments(Arguments):
    filename: str = _NAME
    text: str = Field(min_length=1, description="All of it.")
    title: str = Field(default="", max_length=200, description="Of a new one.")
    kind: WantedKind | None = Field(default=None, description="Of a new one.")
    note: str = NOTE


class WriteDeliverable(BuiltIn):
    name = "write_deliverable"
    schema = WriteDeliverableArguments
    verb = Verb.DRAFT

    def __init__(self, deliverables: Deliverables) -> None:
        self._deliverables = deliverables

    def available(self, ctx: ToolContext) -> bool:
        return not ctx.has_look and super().available(ctx)

    async def __call__(self, ctx: ToolContext, args: WriteDeliverableArguments) -> ToolResult:
        known, filename = await self._known(ctx, args)
        return await self._write(ctx, args, known or await self._create(ctx, args), filename)

    async def _known(
        self, ctx: ToolContext, args: WriteDeliverableArguments
    ) -> tuple[Deliverable | None, str]:
        """The one that this text is for, with the name to store it under if that is new."""
        if found := await find_deliverable(self._deliverables, ctx.job_id, args.filename):
            return found, ""
        name = args.filename
        if await self._page_in_words(ctx, name):
            return None, ""
        return (
            await promised(self._deliverables, ctx.job_id, args.kind, name, usual=_USUAL),
            name,
        )

    async def _create(self, ctx: ToolContext, args: WriteDeliverableArguments) -> Deliverable:
        if page := await self._page_in_words(ctx, args.filename):
            return await self._deliverables.create(
                ctx.job_id, page.kind, page.title, args.filename, used=page.used
            )
        title = args.title or PurePosixPath(args.filename).stem.replace("-", " ").capitalize()
        return await self._deliverables.create(
            ctx.job_id, args.kind or _USUAL, title, args.filename
        )

    async def _page_in_words(self, ctx: ToolContext, filename: str) -> Deliverable | None:
        """The page that this text stands in for, in case it cannot be made right. The person then
        gets the text under the title of the page, and no other promise is kept by it."""
        files = await self._deliverables.of_job(ctx.job_id)
        return next((each for each in files if words_name(each.filename) == filename), None)

    async def _write(
        self,
        ctx: ToolContext,
        args: WriteDeliverableArguments,
        deliverable: Deliverable,
        filename: str,
    ) -> ToolResult:
        await ctx.say(f"Writing {deliverable.title}")
        before = ""
        if ctx.round > 1 and deliverable.current_version:
            before = (await self._deliverables.content(ctx.job_id, deliverable.id)).text or ""
        version = await self._deliverables.write(
            ctx.job_id,
            deliverable.id,
            args.text.encode("utf-8", "replace"),
            note=args.note,
            base_version=last_own(deliverable),
            filename=filename,
        )
        result = await stored(self._deliverables, ctx.job_id, deliverable, version)
        content = await self._deliverables.content(ctx.job_id, deliverable.id)
        said = [result.text]
        if content.text is not None and content.text != args.text:
            said += _not_taken(missing(args.text, content.text))
        if before and content.text:
            changed = await asyncio.to_thread(changed_paragraphs, before, content.text)
            said += _changed(*changed, deliverable.current_version)
        return replace(result, text=" ".join(said))


def _not_taken(sentences: list[str]) -> list[str]:
    if not sentences:
        return []
    return [
        "A person had changed the same sentences since your last version, and theirs stand. Left "
        f"out of yours: {_named(sentences)}. If the instruction asks for one of these, make that "
        "change in their sentence."
    ]


def _changed(count: int, of: int, first: list[str], version: int) -> list[str]:
    """In a later round, so that it notices what it wrote anew without having been asked to."""
    if not count:
        return []
    return [
        f"This changed {count} of {of} paragraphs, among them {_named(first)}. Put back what the "
        f"instruction does not concern: read_file with version {version} has it as it was."
    ]


def _named(texts: list[str]) -> str:
    return ", ".join(f"“{in_one_line(each)}”" for each in texts[:_MOST_NAMED])


class WriteInALookArguments(WriteDeliverableArguments):
    look: str = Field(default="", description="Letter of its look.")


class WriteInALook(WriteDeliverable):
    """The same tool for a job in which something was handed over for its look. Everybody else is
    spared the argument."""

    schema = WriteInALookArguments

    def __init__(self, deliverables: Deliverables, database: Database, looks: Looks) -> None:
        super().__init__(deliverables)
        self._database = database
        self._looks = looks

    def available(self, ctx: ToolContext) -> bool:
        return ctx.has_look and BuiltIn.available(self, ctx)

    async def __call__(self, ctx: ToolContext, args: WriteDeliverableArguments) -> ToolResult:
        wanted = await self._wanted(ctx, getattr(args, "look", ""))
        known, filename = await self._known(ctx, args)
        if wanted:
            _require_fitting(wanted, args.filename, known.kind if known else args.kind or _USUAL)
        deliverable = known or await self._create(ctx, args)
        if wanted:
            await self._deliverables.promise(
                ctx.job_id, deliverable.id, look_file_id=wanted.file.id
            )
        result = await self._write(ctx, args, deliverable, filename)
        given = await self._looks.promised(ctx.job_id, deliverable.id)
        if given is None:
            return result
        letter = given.item.letter
        said = given.problem or f"It has the look of {letter}."
        if ending(result.data["filename"]) in WEB_PAGES:
            said = (
                f"Nobody checks whether a page has the look of {letter}: use its colours and faces."
            )
        return replace(result, text=f"{result.text} {said}")

    async def _wanted(self, ctx: ToolContext, letter: str) -> Item | None:
        if not letter:
            return None
        async with self._database.session() as session:
            items = await given_items(session, ctx)
        offered = [each for each in items if each.use == MaterialUse.LOOK]
        found = next((each for each in offered if each.letter == letter.strip().upper()), None)
        if found is None:
            raise ToolFailed(
                f"{letter} was not given for its look. You can use: "
                f"{', '.join(each.letter for each in offered) or 'none'}."
            )
        return found


def _require_fitting(item: Item, filename: str, kind: DeliverableKind) -> None:
    """Slides are built on slides, and other text on Word files. A page only takes the colours."""
    if ending(filename) in WEB_PAGES:
        return
    is_deck, needs_deck = ending(item.name) in DECKS, kind == DeliverableKind.SLIDES
    if is_deck != needs_deck:
        raise ToolFailed(
            f"{item.letter} is {'slides' if is_deck else 'a Word document'}, and "
            f"{filename} {'is slides' if needs_deck else 'is not'}: it cannot be built "
            "on that. Leave `look` empty."
        )


class EditDeliverableArguments(Arguments):
    filename: str = _NAME
    passage: str = Field(min_length=1, description="Copied exactly.")
    replacement: str = Field(description="Empty removes the passage.")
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
