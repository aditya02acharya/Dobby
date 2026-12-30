"""Finding and opening material. What is opened becomes a numbered source of the job."""

from collections.abc import Sequence
from urllib.parse import urlsplit

from pydantic import Field

from dobby.actions.ledger import Actions
from dobby.actions.opening import ask_to_open
from dobby.contract import Source
from dobby.sources.fetched import FetchOutcome
from dobby.sources.library import Opened, Slice, Sources
from dobby.sources.search.results import SearchResult, SearchStatus
from dobby.sources.search.search import Search

from .base import ToolContext, ToolFailed, ToolResult, in_one_line, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn
from .workspace import holds_data, source_path

_FIRST_READ = 12_000  # characters
_MOST_SECTIONS = 40
_MOST_LINKS = 25
_LONGEST_SITE, _LONGEST_LAST_PART = 24, 14


class SearchWebArguments(Arguments):
    query: str = Field(min_length=2, max_length=400, description="The words.")
    count: int = Field(default=8, ge=1, le=20, description="How many results.")


class SearchWeb(BuiltIn):
    name = "search_web"
    schema = SearchWebArguments
    roles = EVERY_AGENT
    uses_web = True

    def __init__(self, search: Search, sources: Sources) -> None:
        self._search = search
        self._sources = sources

    async def __call__(self, ctx: ToolContext, args: SearchWebArguments) -> ToolResult:
        await ctx.say(f"Searching for “{args.query}”")
        result = await self._search.search(args.query, limits=ctx.limits, count=args.count)
        if result.hits:  # titles and snippets are written by strangers, like the pages themselves
            await self._sources.mark_read(
                ctx.job_id,
                untrusted=True,
                given=[hit.url for hit in result.hits],
                epoch=ctx.epoch,
            )
        data = {
            "query": args.query,
            "status": result.status,
            "hits": len(result.hits),
            "dropped": result.dropped.published_later,  # disclosed with the outcome
        }
        # `result.note` already says in sentences which of the three outcomes this is.
        match result.status:
            case SearchStatus.OK:
                note = f"\n{result.note}" if result.note else ""
                text = f"{outside('search results', _hits(result))}{note}\nOpen a result to use it."
            case SearchStatus.EMPTY:
                text = f"Nothing for “{args.query}”. {result.note}"
            case SearchStatus.FAILED:
                text = (
                    f"{result.note}\n"
                    "Try it once more with other words. If that fails too, open an address you "
                    "already know, or go on without the search and say that it was not possible."
                )
        return ToolResult(text, data, failed=result.status == SearchStatus.FAILED)


class OpenPageArguments(Arguments):
    url: str = Field(description="Full address, from a search result, a page or the person.")


class OpenPage(BuiltIn):
    name = "open_page"
    schema = OpenPageArguments
    roles = EVERY_AGENT
    uses_web = True

    def __init__(self, sources: Sources, actions: Actions | None = None) -> None:
        self._sources = sources
        self._actions = actions

    async def __call__(self, ctx: ToolContext, args: OpenPageArguments) -> ToolResult:
        await ctx.say(f"Opening {_short_address(args.url)}")
        opened = await self._sources.open_web(
            ctx.job_id, args.url, limits=ctx.limits, epoch=ctx.epoch
        )
        if opened.outcome == FetchOutcome.NEEDS_A_PERSON and self._actions is not None:
            return await ask_to_open(self._actions, ctx, args.url)
        source = _source_of(opened)
        await ctx.say(f"Reading {source.title}")
        text = await _beginning(self._sources, ctx.job_id, opened)
        return ToolResult(text, _source_data(source) | {"new": opened.new})


class ReadSourceArguments(Arguments):
    source: int = Field(ge=1, description="Number of the source: 7 for [source 7].")
    find: str = Field(default="", description="Words to look for. Returns the passages.")
    section: str = Field(default="", description="A section, page or sheet.")
    start: int = Field(default=0, ge=0, description="First character.")


class ReadSource(BuiltIn):
    name = "read_source"
    schema = ReadSourceArguments
    roles = EVERY_AGENT

    def __init__(self, sources: Sources) -> None:
        self._sources = sources

    async def __call__(self, ctx: ToolContext, args: ReadSourceArguments) -> ToolResult:
        if args.find:
            return await self._find(ctx, args)
        part = await self._sources.read(
            ctx.job_id,
            args.source,
            section=args.section,
            start=args.start,
            length=_FIRST_READ,
            strand_id=ctx.strand_id,
        )
        await ctx.say(f"Reading {part.source.title}")
        text = _slice(part)
        data = _source_data(part.source) | {"start": part.start}
        pieces = [(part.start, part.end, part.text)]
        return ToolResult(text, data | shown(text, pieces, part.source.id))

    async def _find(self, ctx: ToolContext, args: ReadSourceArguments) -> ToolResult:
        await ctx.say(f"Looking for “{args.find}” in source {args.source}")
        passages = await self._sources.find(
            ctx.job_id, args.source, args.find, strand_id=ctx.strand_id
        )
        data = {"source": args.source, "find": args.find, "passages": len(passages)}
        if not passages:
            return ToolResult(
                f"Source {args.source} does not contain “{args.find}”. Try other words, or read a "
                "section.",
                data,
            )
        found = "\n\n".join(
            f"[at {passage.start}{f', {passage.section}' if passage.section else ''}]\n"
            f"{passage.before}{passage.text}{passage.after}"
            for passage in passages
        )
        return ToolResult(outside(f"source {args.source}", found), data)


async def _beginning(sources: Sources, job_id: str, opened: Opened) -> str:
    source = _source_of(opened)
    part = await sources.read(job_id, source.number, length=_FIRST_READ)
    notes = [] if opened.new else ["You had already opened this one; it has not changed."]
    if opened.message:
        notes.append(opened.message)
    file = source_path(source.number, source.url)
    if holds_data(file):
        notes.append(
            f"Programs find it in the workspace as {file}: read it there, do not retype it."
        )
    links = "\n".join(f"- {link.text}: {link.url}" for link in opened.links[:_MOST_LINKS])
    if links:
        notes.append(f"Links on it:\n{outside(f'source {source.number}', links)}")
    return "\n\n".join([_slice(part), *notes])


def _source_of(opened: Opened) -> Source:
    if opened.source is None:
        raise ToolFailed(f"{opened.message} Nothing was read.", outcome=opened.outcome)
    return opened.source


def _slice(part: Slice) -> str:
    source = part.source
    lines = [describe_source(source)]
    if part.section:
        lines.append(f"This is from: {in_one_line(part.section)}.")
    if part.start == 0 and len(part.sections) > 1:
        names = "; ".join(map(in_one_line, part.sections[:_MOST_SECTIONS]))
        more = len(part.sections) - _MOST_SECTIONS
        lines.append(f"Sections: {names}{f' and {more} more' if more > 0 else ''}.")
    lines.append(outside(f"source {source.number}", part.text))
    if part.more:
        lines.append(
            f"Characters {part.start} to {part.end} of {source.size_chars}. Continue with "
            f"read_source, source {source.number}, start {part.end}, or use find."
        )
    return "\n".join(lines)


def shown(result: str, pieces: Sequence[tuple[int, int, str]], source_id: str) -> dict[str, object]:
    """Which part of a source stands where in a result, so that the engine can count what a model
    was really sent. `pieces` are start and end in the source, and the words as they are shown."""
    found = []
    for start, end, words in pieces:
        at = result.find(words)
        place = (at, at + len(words)) if at >= 0 else (0, len(result))  # a mark in it was changed
        found.append({"source_id": source_id, "range": [start, end], "place": list(place)})
    return {"shown": found}


def describe_source(source: Source) -> str:
    """One line that names a source the way it should be named to a reader."""
    facts = [
        in_one_line(source.author or source.publisher),
        f"published {source.published_at:%d %B %Y}" if source.published_at else "no date stated",
        in_one_line(source.version),
        source.url or "",
    ]
    about = ", ".join(filter(None, facts))
    return f"[source {source.number}] “{in_one_line(source.title)}” ({about})"


def _source_data(source: Source) -> dict[str, object]:
    return {"source": source.number, "source_id": source.id, "title": source.title}


def _hits(result: SearchResult) -> str:
    return "\n\n".join(
        f"{position}. {hit.title}\n{hit.url}\n"
        f"{f'{hit.published_at:%Y-%m-%d}. ' if hit.published_at else ''}{hit.snippet}".strip()
        for position, hit in enumerate(result.hits, 1)
    )


def _short_address(url: str) -> str:
    """The site and the last part of the path. This stands in the head of the job, in one line."""
    try:
        parts = urlsplit(url)
    except ValueError:
        parts = None
    if parts is None or not parts.netloc:  # it will not open either
        return url[: _LONGEST_SITE + _LONGEST_LAST_PART]
    last = parts.path.rstrip("/").rpartition("/")[2]
    if len(last) > _LONGEST_LAST_PART:
        last = f"{last[: _LONGEST_LAST_PART - 1]}…"
    host = parts.netloc.rpartition("@")[2].removeprefix("www.")
    if len(host) > _LONGEST_SITE:
        host = f"…{host[1 - _LONGEST_SITE :]}"  # its end says whose it is
    between = "/…/" if parts.path.strip("/").count("/") else "/"
    return f"{host}{between}{last}" if last else host
