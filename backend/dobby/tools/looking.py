"""Looking at a page or a picture, instead of reading its words."""

import asyncio
import base64
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from typing import Any

from pydantic import Field

from dobby.contract import Deliverable, DeliverableKind, SpendPurpose
from dobby.core.office import DECKS
from dobby.deliverables import Deliverables
from dobby.deliverables.formats import MARKDOWN, OFFICE, WEB_PAGES, ending
from dobby.deliverables.preview import AS_SHOWN
from dobby.gateway.client import ModelClient
from dobby.gateway.errors import ImagesUnsupported
from dobby.gateway.registry import ModelRegistry
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import Prompts
from dobby.sandbox.browser_models import BrowseRequest, Viewport
from dobby.sandbox.errors import SandboxFileMissing
from dobby.sources.extraction.kinds import is_image
from dobby.sources.library import Sources
from dobby.sources.material_rows import Item, items_of, named, unpacked
from dobby.sources.quotable import why_not_read
from dobby.store.blobs import Blobs
from dobby.store.session import Database

from .base import Picture, ToolContext, ToolFailed, ToolResult, in_one_line, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn
from .delivering import find_deliverable
from .seeing import as_picture
from .workspace import SUPPLIED, Workspace, given_items

_PICTURES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"})
_TIFF = (b"II*\x00", b"MM\x00*")  # what a scanner or a fax writes, with many pages
_DRAWN = frozenset(
    OFFICE | {".pdf", ".svg", ".doc", ".odt", ".rtf", ".ppt", ".odp", ".xls", ".ods"}
)
_LOOKED_AT = _PICTURES | WEB_PAGES | DECKS | {".pdf", ".svg", ".ppt", ".odp"}
_DESIGNED = {DeliverableKind.SLIDES, DeliverableKind.DESIGN, DeliverableKind.INTERACTIVE}
_SIZES = (  # of a web page: "page 1" and "page 2"
    Viewport(name="desktop", width=1280, height=800),
    Viewport(name="phone", width=390, height=844),
)
_DPI = 130
_LONGEST_ANSWER = 1_500  # tokens
_NOT_A_SOURCE = (
    "What you read in a picture has no place that can be quoted: say so where it matters."
)


def can_be_seen(filename: str) -> bool:
    return ending(filename) in _PICTURES | _DRAWN | WEB_PAGES | MARKDOWN


def worth_seeing(given: Iterable[str], promised: Iterable[DeliverableKind]) -> bool:
    """Whether a job has anything whose look matters: names of its material, and what it makes."""
    return any(ending(name) in _LOOKED_AT for name in given) or not _DESIGNED.isdisjoint(promised)


class LookAtArguments(Arguments):
    name: str = Field(
        min_length=1, description="B, B/plan.png, a deliverable or a path in the workspace."
    )
    page: int = Field(
        default=1, ge=1, description="Page or slide. Of a web page, 1 is a desktop and 2 a phone."
    )
    question: str = Field(
        default="", max_length=500, description="What you want to know from looking."
    )


@dataclass(frozen=True)
class _Seen:
    data: bytes
    words: str  # "Page 3 of 12 of B"
    looked: dict[str, Any] | None = None  # the part of the material that it is


class LookAt(BuiltIn):
    name = "look_at"
    schema = LookAtArguments
    roles = EVERY_AGENT

    def __init__(
        self,
        database: Database,
        blobs: Blobs,
        sources: Sources,
        deliverables: Deliverables,
        workspace: Workspace,
        models: ModelClient,
        catalogue: ModelRegistry,
        prompts: Prompts,
    ) -> None:
        self._database = database
        self._blobs = blobs
        self._sources = sources
        self._deliverables = deliverables
        self._workspace = workspace
        self._models = models
        self._catalogue = catalogue
        self._prompts = prompts

    def available(self, ctx: ToolContext) -> bool:
        return super().available(ctx) and ctx.to_see and (ctx.sees or bool(ctx.eyes))

    async def __call__(self, ctx: ToolContext, args: LookAtArguments) -> ToolResult:
        name = args.name.strip()
        async with self._database.session() as session:
            every = await items_of(session, ctx.job_id, also_replaced=True)
            letters = {item.letter for item in await given_items(session, ctx, also_replaced=True)}
        if found := named(every, name):
            item, member = found
            if item.letter not in letters:
                raise ToolFailed(f"{item.letter} is not part of this assignment.")
            if why := why_not_read(item.row):
                raise ToolFailed(f"{why}, so it is not looked at.")
            seen = await self._supplied(ctx, item, member, args.page)
        elif deliverable := await find_deliverable(self._deliverables, ctx.job_id, name):
            look = next((item for item in every if item.letter == deliverable.look), None)
            if look:  # the pages show what its masters say
                await self._count_as_read(ctx, look)
            seen = await self._delivered(ctx, deliverable, args.page)
        else:
            path = name.removeprefix("./")
            await ctx.say(f"Looking at {PurePosixPath(path).name}")
            seen = await self._in_workspace(ctx, path, in_one_line(path), args.page)
        picture = await as_picture(self._blobs, seen.data, seen.words)
        looked = {"looked": seen.looked | {"sha256": picture.sha256}} if seen.looked else {}
        if not ctx.sees:
            result = await self._asked(ctx, picture, args.question)
            return replace(result, data=result.data | looked)
        text = f"{picture.words} follows as a picture. {_NOT_A_SOURCE if seen.looked else ''}"
        data = {"title": seen.words} | looked
        return ToolResult(text.strip(), data, pictures=(picture,))

    # --- where the picture comes from ----------------------------------------------------------

    async def _supplied(self, ctx: ToolContext, item: Item, member: str, page: int) -> _Seen:
        name = member or item.name
        words = in_one_line(f"{item.letter}/{member}" if member else item.letter)
        await ctx.say(f"Looking at {in_one_line(name)}")
        if not member and can_be_seen(name) and await self._is_one_picture(item):
            page = 1
            await self._count_as_read(ctx, item)
            data, words = await self._blobs.get(item.file.sha256), f"The picture {words}"
        else:
            path = f"{unpacked(item.name)}/{member}" if member else item.name
            path = f"{SUPPLIED}/{path}"
            seen = await self._in_workspace(ctx, path, words, page)
            data, words = seen.data, seen.words
        return _Seen(data, words, {"file_id": item.file.id, "member": member, "page": page})

    async def _count_as_read(self, ctx: ToolContext, item: Item) -> None:
        await self._sources.mark_read(
            ctx.job_id, private=item.file.private, untrusted=True, epoch=ctx.epoch
        )

    async def _is_one_picture(self, item: Item) -> bool:
        """Then no program has to open it. A photograph is often called scan.pdf, so the name does
        not say."""

        def first_bytes() -> bytes:
            with self._blobs.path(item.file.sha256).open("rb") as file:
                return file.read(16)

        data = await asyncio.to_thread(first_bytes)
        if data.startswith(_TIFF):
            return False
        named_so = ending(item.name) in _PICTURES and not data.startswith(b"%PDF-")
        return is_image(data) or named_so

    async def _delivered(self, ctx: ToolContext, given: Deliverable, page: int) -> _Seen:
        await ctx.say(f"Looking at {given.title}")
        number, words = given.current_version, in_one_line(given.filename)
        if not number:
            raise ToolFailed(f"{words} has not been written yet.")
        if ending(given.filename) in WEB_PAGES:
            data = await self._deliverables.finished(given.id, number, "html")
            space = ctx.record_id("look")  # one of its own, where no program of the job looks
            try:
                await self._workspace.sandbox.put(space, "page.html", data)
                return await self._opened(space, "page.html", words, page, as_shown=True)
            finally:
                await self._workspace.sandbox.clear(space)
        total = await self._deliverables.render(given.id, number)
        if page > total > 0:
            raise ToolFailed(f"{words} has {total} pages.")
        drawn = await self._deliverables.page(ctx.job_id, given.id, number, page)
        return _Seen(
            await self._blobs.get(drawn), f"Page {page} of {total} of {words}, version {number}"
        )

    async def _in_workspace(self, ctx: ToolContext, path: str, words: str, page: int) -> _Seen:
        if not can_be_seen(path):
            raise ToolFailed(
                f"{words} has no pages to look at. Read it with read_file or run_code."
            )
        missing = await self._workspace.prepare(ctx.job_id, ctx.epoch)
        try:
            return await self._drawn(ctx.job_id, path, words, page)
        except SandboxFileMissing as error:
            raise ToolFailed(missing or error.message) from error

    async def _drawn(self, job_id: str, path: str, words: str, page: int) -> _Seen:
        if ending(path) in WEB_PAGES:
            return await self._opened(job_id, path, words, page)
        sandbox = self._workspace.sandbox
        drawn = await sandbox.render(job_id, path, dpi=_DPI, first_page=page, max_pages=1)
        data = await sandbox.result(job_id, drawn.result_id, drawn.pages[0].name)
        whole = drawn.page_count == 1
        return _Seen(data, words if whole else f"Page {page} of {drawn.page_count} of {words}")

    async def _opened(
        self, space: str, path: str, words: str, page: int, *, as_shown: bool = False
    ) -> _Seen:
        size = _SIZES[min(page, len(_SIZES)) - 1]
        request = BrowseRequest(
            path=path, viewports=[size], accessibility=False, **(AS_SHOWN if as_shown else {})
        )
        result = await self._workspace.sandbox.browse(space, request)
        name = result.visits[0].screenshots[0].name
        data = await self._workspace.sandbox.result(space, result.result_id, name)
        return _Seen(data, f"{words} on a {size.name}")

    # --- for a model that does not see ---------------------------------------------------------

    async def _asked(self, ctx: ToolContext, picture: Picture, question: str) -> ToolResult:
        name = in_one_line((await self._catalogue.get(ctx.eyes)).name)
        prompt = self._prompts.render(
            "look", model=ctx.eyes, what=picture.words, question=question.strip()
        )
        await self._prompts.record(ctx.job_id, prompt)
        encoded = base64.b64encode(await self._blobs.get(picture.sha256)).decode()
        shown = {"url": f"data:{picture.media_type};base64,{encoded}"}
        call = ModelCall(
            model_ref=ctx.eyes,
            system=prompt.text,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt.messages()[0]["content"]},
                        {"type": "image_url", "image_url": shown},
                    ],
                }
            ],
            purpose=SpendPurpose.WORK,
            job_id=ctx.job_id,
            strand_id=ctx.strand_id,
            max_output=_LONGEST_ANSWER,
        )
        try:
            said = (await self._models.complete(call)).text.strip()
        except ImagesUnsupported as error:
            raise ToolFailed(f"Nobody can look at it: {error.message}") from error
        if not said:
            raise ToolFailed(f"{name} said nothing about it. Go on without the picture.")
        text = f"{picture.words}, as {name} saw it. {_NOT_A_SOURCE}\n{outside(name, said)}"
        return ToolResult(text, {"title": picture.words, "seen_by": ctx.eyes})
