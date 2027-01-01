"""Opening what was made in a browser, the way its recipient will. Checks share the visits."""

from collections.abc import Iterable, Mapping, Sequence

from dobby.deliverables.page_look import PageLook, look_at_page
from dobby.deliverables.preview import AS_SHOWN
from dobby.sandbox.browser_models import BrowseRequest, BrowseResult, Step, Viewport, Visit
from dobby.store.tables import DeliverableRow

from .context import CheckContext

_PAGE = "page.html"
_LONG_S = 400.0  # a page with many controls or questions, at two sizes, or a busy computer


async def visit(ctx: CheckContext, steps: tuple[Step, ...] = ()) -> BrowseResult | None:
    """Opened on a desktop and a phone. None when there is no page in it.

    A page for use is opened in the frame of Dobby's preview. Without steps of its own, the visit
    also tries every control.
    """
    if ctx.records.is_page(ctx.deliverable):
        return await _in_preview(ctx, steps)

    async def open_it() -> BrowseResult | None:
        site = await ctx.project()
        if site.start_page is None:
            return None
        return await _browse(ctx, site.files, BrowseRequest(path=site.start_page, steps=steps))

    return await ctx.round.once(("visit", ctx.deliverable.id, steps), open_it)


async def finished_page(ctx: CheckContext, page: DeliverableRow | None = None) -> bytes:
    """The page for use as it is handed over."""
    deliverable = page or ctx.deliverable
    number = ctx.version_of(deliverable).number

    async def finish() -> bytes:
        return await ctx.bench.deliverables.finished(deliverable.id, number, "html")

    return await ctx.round.once(("finished", deliverable.id, number), finish)


async def look_at(ctx: CheckContext, page: DeliverableRow | None = None) -> PageLook:
    """What the tool finds that its maker had too, and its pictures."""
    chosen = page or ctx.deliverable

    async def look() -> PageLook:
        return await look_at_page(ctx.bench.sandbox, await finished_page(ctx, chosen))

    return await ctx.round.once(("look", chosen.id, ctx.version_of(chosen).number), look)


async def _in_preview(ctx: CheckContext, steps: tuple[Step, ...]) -> BrowseResult:
    async def open_it() -> BrowseResult:
        request = BrowseRequest(
            path=_PAGE,
            steps=steps,
            **AS_SHOWN,
            operate=not steps,
            accessibility=not steps,
            timeout_s=_LONG_S,
        )
        return await _browse(ctx, {_PAGE: await finished_page(ctx)}, request)

    return await ctx.round.once(("preview", ctx.deliverable.id, steps), open_it)


async def from_disk(ctx: CheckContext) -> BrowseResult:
    """The page for use, opened as a file, with nothing beside it."""
    request = BrowseRequest(path=_PAGE, view="file", accessibility=False, timeout_s=_LONG_S)
    return await _browse(ctx, {_PAGE: await finished_page(ctx)}, request)


async def carried_out(ctx: CheckContext, steps: Sequence[Step]) -> Visit:
    """Steps in the preview's frame, once, at the size of a desktop."""
    request = BrowseRequest(
        path=_PAGE,
        steps=steps,
        viewports=[Viewport(name="desktop", width=1280, height=800)],
        **AS_SHOWN,
        accessibility=False,
        timeout_s=_LONG_S,
    )
    result = await _browse(ctx, {_PAGE: await finished_page(ctx)}, request)
    return result.visits[0]


async def _browse(
    ctx: CheckContext, files: Mapping[str, bytes], request: BrowseRequest
) -> BrowseResult:
    async with ctx.workspace() as space:
        for path, data in files.items():
            await space.put(path, data)
        return await space.sandbox.browse(space.id, request)


def outside(visits: Iterable[Visit]) -> list[str]:
    """Addresses on the internet that the page asked for. The sandbox has no way to them."""
    asked = [each for visit in visits for each in visit.failed_requests]
    return list(dict.fromkeys(each.url for each in asked if each.reason == "offline"))


def problems(visits: Sequence[Visit]) -> list[str]:
    """What went wrong while it opened, apart from what needs the internet."""
    elsewhere, found = outside(visits), []
    for each in visits:
        where = f"On a {each.viewport.name}: "
        found += [
            f"{where}{line.text}"
            for line in each.console
            if line.level in {"error", "exception"} and not _is_about_network(line.text)
        ]
        missing = [asked.url for asked in each.failed_requests if asked.reason == "missing"]
        found += [f"{where}{address} is missing." for address in missing]
        found += [
            f"{where}the picture {address} does not show."
            for address in each.broken_images
            if address not in elsewhere
        ]
        if each.overflows_sideways:
            found.append(f"{where}the page is wider than the screen.")
        if not each.text.strip() and not each.screenshots:
            found.append(f"{where}the page is empty.")
    return list(dict.fromkeys(found))


def _is_about_network(message: str) -> bool:
    """The sandbox has no internet, which is not a defect of the page."""
    return "net::ERR_" in message or "Failed to load resource" in message
