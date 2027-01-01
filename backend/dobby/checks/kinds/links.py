"""Links: whether a reader who follows one arrives somewhere."""

import asyncio
import io
import re
import zipfile
from collections.abc import Iterable, Sequence
from html import unescape
from pathlib import PurePosixPath
from urllib.parse import unquote

import pypdf
from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from dobby.checks.context import CheckContext
from dobby.checks.opening import suffix
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, could_not_run, failed, passed
from dobby.checks.words import count, quoted
from dobby.contract import DeliverableKind, SourceKind
from dobby.deliverables.formats import OFFICE, WEB_PAGES
from dobby.evidence.marks import without_markers
from dobby.sources.fetched import Fetched, FetchOutcome
from dobby.sources.known import Known

from .documents import PAGED, headings, without_fences
from .every_file import text_proof

# An address can have brackets of its own: "https://…/Python_(language)".
_LINK = re.compile(
    r"(?<!!)\[([^\[\]^]{1,300})\]\(<?((?:[^()\s>\[]|\([^()\s>\[]*\)){1,2000})>?(?:\s+\"[^\"]*\")?\)"
    r"|(https?://(?:[^\s<>()\]\"“”«»]|\([^\s<>()]*\))+)"
)
_AFTER_IT = ".,;:!?'’‘*`"  # the sentence and its emphasis go on, and the address does not
_RELATION = re.compile(r"<Relationship\b[^>]*>")
_TARGET = re.compile(r"\bTarget=\"([^\"]+)\"")
_MARKUP = WEB_PAGES | {".svg"}
_TARGETS = "//a/@href | //area/@href | //a/@*[name()='xlink:href']"
_WEB = ("http://", "https://")
_AT_ONCE = 6
_MOST = 60  # addresses tried
# The site is there, and does not want to be read by a program.
_ANSWERED = frozenset(
    {
        FetchOutcome.DENIED,
        FetchOutcome.RATE_LIMITED,
        FetchOutcome.DISALLOWED_BY_SITE,
        FetchOutcome.TOO_LARGE,
        FetchOutcome.UNSUPPORTED,
    }
)
_BROKEN = frozenset({FetchOutcome.NOT_FOUND, FetchOutcome.BAD_ADDRESS})

type _Link = tuple[str, str]  # what the reader sees, and where it leads


class LinksLeadSomewhere(Checker):
    key = "links_lead_somewhere"
    name = "Links lead somewhere"
    description = "Links inside the text have a target, and web addresses answered when tried."
    closes_when = "every link leads to a page, file or section that exists"
    stage = Stage.SANDBOX  # it waits for the network
    kinds = PAGED | {DeliverableKind.ANSWER}
    watches = frozenset({Watch.FILE, Watch.NAMES})

    async def run(self, ctx: CheckContext) -> CheckResult:
        name = ctx.deliverable.filename
        # The source of a page also names addresses that are no links, such as its namespaces.
        text = "" if suffix(name) in _MARKUP else without_fences(await ctx.text())
        hidden = await asyncio.to_thread(_embedded, name, await ctx.data())
        links = list(dict.fromkeys([*_written(text), *hidden]))
        if not links:
            return passed("It has no links.")
        opened = {each.url for each in ctx.records.sources if each.url}
        wanted = list(dict.fromkeys(url for _, url in links if url.startswith(_WEB)))
        due = [url for url in wanted if url not in opened]
        pages = await _tried(ctx, due[:_MOST])
        broken = _lost_inside(links, text, [each.filename for each in ctx.records.deliverables])
        broken += [
            f"{page.url} does not work: {page.message}" for page in pages if page.outcome in _BROKEN
        ]
        if broken:
            return failed(broken[0], text_proof("Links", broken))
        silent = [page for page in pages if not page.ok and page.outcome not in _ANSWERED]
        given = await _given(ctx) if silent else ""
        unknown = [f"{page.url}: {page.message}" for page in silent if page.url not in given]
        unknown += [f"{url}: too many links to try them all" for url in due[_MOST:]]
        if unknown:
            return could_not_run(
                f"{count(len(unknown), 'address', 'addresses')} could not be tried. "
                f"First: {unknown[0]}",
                text_proof("Not tried", unknown),
                resolution="each address has been opened, or is taken out",
                plain=f"Nobody could try the link to {unknown[0].partition(': ')[0]}.",
                to_do="Open it yourself, and accept it if it leads to the right place.",
            )
        shy = [f"{page.url}: {page.message}" for page in pages if page.outcome in _ANSWERED]
        note = f" {count(len(shy), 'site')} answered without showing the page." if shy else ""
        return passed(
            f"{count(len(links), 'link')} lead somewhere.{note}",
            *([text_proof("Not shown to a program", shy)] if shy else []),
        )


def _written(text: str) -> list[_Link]:
    found = []
    for match in _LINK.finditer(text):
        address = (match[2] or match[3].rstrip(_AFTER_IT)).replace("&amp;", "&")
        found.append((match[1] or address, address))
    return found


def _embedded(filename: str, data: bytes) -> list[_Link]:
    """Links behind words of a page, an Office or a PDF file, which its text does not show."""
    kind = suffix(filename)
    if kind in _MARKUP:
        page = etree.fromstring(data, etree.HTMLParser(encoding="utf-8", huge_tree=True))
        # None: there is nothing in it, or only a comment.
        targets = page.xpath(_TARGETS) if page is not None else []
        # A page can be a part of a site that has the others. A drawing stands alone.
        followed = _WEB if kind != ".svg" else (*_WEB, "")
        found = [each for each in (str(target).strip() for target in targets) if each]
        found = [each for each in found if each[0] != "#" and each.startswith(followed)]
    elif kind == ".pdf":
        notes = [
            note.get_object()
            for page in pypdf.PdfReader(io.BytesIO(data)).pages
            for note in page.get("/Annots") or ()
        ]
        found = [str(note["/A"]["/URI"]) for note in notes if "/URI" in (note.get("/A") or {})]
    elif kind in OFFICE:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            relations = [
                relation
                for part in package.namelist()
                if part.endswith(".rels")
                for relation in _RELATION.findall(package.read(part).decode("utf-8", "replace"))
                if "/hyperlink" in relation and 'TargetMode="External"' in relation
            ]
        found = [unescape(target[1]) for each in relations if (target := _TARGET.search(each))]
    else:
        found = []
    return [(address, address) for address in found]


def _lost_inside(links: Sequence[_Link], text: str, filenames: Iterable[str]) -> list[str]:
    """Links to a heading or to a file beside this one that is not there."""
    anchors = {_anchor(name) for _, name in headings(text)}
    names = {name.casefold() for name in filenames}
    lost = []
    for label, target in links:
        if target.startswith("#"):
            if unquote(target[1:]).casefold() not in anchors:
                lost.append(f"{quoted(label)} leads to {target}, which is not a heading here.")
        elif not re.match(r"[a-z][a-z0-9+.-]*:|//", target, re.IGNORECASE):
            file = PurePosixPath(unquote(target.partition("#")[0])).name
            if file.casefold() not in names:
                lost.append(f"{quoted(label)} leads to {target}, which is not delivered with it.")
    return lost


def _anchor(heading: str) -> str:
    plain = re.sub(r"[^\w\s-]", "", without_markers(heading).casefold())
    return re.sub(r"\s", "-", plain.strip())


async def _tried(ctx: CheckContext, urls: Sequence[str]) -> list[Fetched]:
    """Trying an address sends it, and the agent wrote these. So after the job has read private
    material, one that it was not given is left for a person to try."""
    known = Known(ctx.bench.database, ctx.bench.blobs)
    room = asyncio.Semaphore(_AT_ONCE)

    async def one(url: str) -> Fetched:
        async with room:
            if await known.made_up_address(ctx.records.job.id, url):
                message = "Not opened, because the agent wrote it after reading private material."
                return Fetched(FetchOutcome.NEEDS_A_PERSON, url, url, message)
            return await ctx.bench.fetcher.get(url, limits=ctx.records.limits)

    return list(await asyncio.gather(*(one(url) for url in urls)))


async def _given(ctx: CheckContext) -> str:
    """What the person said and supplied. An address from there is theirs to vouch for."""
    records = ctx.records
    files = [each for each in records.sources if each.kind in {SourceKind.FILE, SourceKind.PERSON}]
    said = [records.job.request, *(each.text for each in records.typed)]
    return "\n".join([*said, *[await ctx.source_text(each) for each in files]])
