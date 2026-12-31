"""Finding something again that is no longer in view: by its number, or by words about it."""

from pydantic import Field

from dobby.store.session import Database

from .base import ToolContext, ToolFailed, ToolResult, in_one_line, outside
from .builtin import EVERY_AGENT, Arguments, BuiltIn
from .lists import NAMES
from .reading import shown
from .references import Found, References
from .searching import AT_ONCE, Passage, search, words_in

_LENGTH = 12_000  # characters
_BY_OTHERS = ("results", "reports")  # they may hold words of a page or a file


class RecallArguments(Arguments):
    id: str = Field(default="", description="r417, c12, i3, source 7, or claims.")
    words: str = ""
    start: int = Field(default=0, ge=0, description="Where to go on.")


class Recall(BuiltIn):
    name = "recall"
    schema = RecallArguments
    roles = EVERY_AGENT

    def __init__(self, database: Database, references: References) -> None:
        self._database = database
        self._references = references

    async def __call__(self, ctx: ToolContext, args: RecallArguments) -> ToolResult:
        if args.words.strip():
            return await self._find(ctx, args)
        ref = args.id.strip()
        if not ref:
            raise ToolFailed(f"Give words to look for, or an id: r417, or {', '.join(NAMES)}.")
        return _piece(await self._references.open(ctx, ref), args.start)

    async def _find(self, ctx: ToolContext, args: RecallArguments) -> ToolResult:
        words = words_in(args.words)
        if not words:
            raise ToolFailed("Give words that are special to it, such as a name or a figure.")
        async with self._database.session() as session:
            hits = await search(
                session,
                ctx,
                words,
                skip=args.start,
            )
        data = {"words": args.words, "found": hits.total}
        if not hits.passages:
            text = f"Nothing recorded has these words: {', '.join(words)}. Try others."
            return ToolResult(text if not args.start else "There are no more.", data)
        last = args.start + len(hits.passages)
        lines = [f"{args.start + 1} to {last} of {hits.total}, the closest first:"]
        lines += map(_shown, hits.passages)
        if last < hits.total:
            lines.append(f"For the next {AT_ONCE} use start {last}. Rarer words find it sooner.")
        return ToolResult("\n\n".join(lines), data)


def _piece(found: Found, start: int) -> ToolResult:
    part = found.text[start : start + _LENGTH]
    if not part:
        return ToolResult("There is nothing after that point.", {"id": found.ref})
    data = {"id": found.ref, "title": found.what, "start": start}
    end, whole = start + len(part), len(found.text)
    more = f"\n[Characters {start} to {end} of {whole}. Continue at {end}.]" if end < whole else ""
    if found.source_id:
        text = f"{found.what}\n{outside(found.origin, part)}{more}"
        first = found.start + start
        pieces = [(first, first + len(part), part)]
        return ToolResult(text, data | shown(text, pieces, found.source_id))
    # What was marked as somebody else's words must be marked in every part of it.
    origin = "an earlier result" if "<outside from=" in found.text else ""
    return ToolResult(part + more, data, origin=origin)


def _shown(passage: Passage) -> str:
    step = f", step {passage.step}" if passage.step is not None else ""
    about = f", {in_one_line(passage.about)}" if passage.about.strip() else ""
    place = "" if passage.whole else f", from character {passage.start}"
    text = passage.text.strip()
    if passage.kind in _BY_OTHERS:
        text = outside(passage.ref, text)
    return f"{passage.ref}, {passage.kind}{step}{about}{place}:\n{text}"
