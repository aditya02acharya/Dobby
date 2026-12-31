"""The lead decides what stays in its view when the view is made small again."""

import re

from pydantic import Field
from sqlalchemy import select

from dobby.contract import Profile, Verb
from dobby.core.tokens import text_tokens
from dobby.store.session import Database
from dobby.store.tables import CutRow, MessageRow, StrandRow, ToolCallRow
from dobby.store.tables.base import JsonDict

from .base import ToolContext, ToolFailed, ToolResult, in_one_line
from .builtin import Arguments, BuiltIn
from .references import Found, References, result_number

MOST_KEPT = 10  # items
KEPT_SHARE = 0.15  # of what is filled of the window
_LEAST_WINDOW = 32_000  # tokens; below that there is no room for a choice
_BINDING = re.compile(
    r"\s*(?:(?:the\s+)?(?:request|brief|limits|rules|instructions?|agreement)|[ip]\d+|line\s+\d+)\s*",
    re.IGNORECASE,
)
_BY_NUMBER = re.compile(r"r\d+|source \d+")
_STAYS = "That is part of the agreement and stays."


class KeepInViewArguments(Arguments):
    keep: list[str] = Field(
        default=[], max_length=MOST_KEPT, description="r40, source 7: Costs, report.md, B: 40-55."
    )
    let_go: list[str] = Field(default=[], max_length=50, description="The same, no longer needed.")
    why: str = Field(default="", max_length=200, description="What you keep it for.")


class KeepInView(BuiltIn):
    name = "keep_in_view"
    schema = KeepInViewArguments
    verb = Verb.DRAFT  # so that two calls of one turn run one after the other

    def __init__(self, database: Database, references: References) -> None:
        self._database = database
        self._references = references

    def available(self, ctx: ToolContext) -> bool:
        wide = ctx.working >= _LEAST_WINDOW and ctx.profile != Profile.GUIDED
        return wide and super().available(ctx)

    async def __call__(self, ctx: ToolContext, args: KeepInViewArguments) -> ToolResult:
        if any(_BINDING.fullmatch(each) for each in args.let_go):
            raise ToolFailed(_STAYS)
        if any(_BINDING.fullmatch(each) for each in args.keep):
            raise ToolFailed(f"{_STAYS} It is always in view.")
        if not (args.keep or args.let_go):
            raise ToolFailed("Name what to keep or what to let go, by its number.")
        wanted = [await self._references.open(ctx, each) for each in args.keep]
        let_go = [_plain(each) for each in args.let_go]
        async with self._database.session() as session:
            strand = await session.get_one(StrandRow, ctx.strand_id, with_for_update=True)
            _require_known(let_go, {each["ref"] for each in strand.kept})
            refs = {each.ref for each in wanted}
            stays = [each for each in strand.kept if each["ref"] not in {*refs, *let_go}]
            kept = [*stays, *(_row(each, args.why, ctx.step) for each in wanted)]
            most, taken = int(ctx.working * KEPT_SHARE), sum(each["tokens"] for each in kept)
            _require_room(kept, wanted, most, taken)
            strand.kept = kept
            before = [ref for ref in strand.let_go if ref not in refs]
            strand.let_go = list(dict.fromkeys([*before, *let_go]))
            cut = await session.scalar(
                select(CutRow)
                .where(CutRow.strand_id == ctx.strand_id)
                .order_by(CutRow.number.desc())
                .limit(1)
            )
            shown = select(ToolCallRow.number).join(
                MessageRow, MessageRow.id == ToolCallRow.message_id
            )
            shown = shown.where(
                ToolCallRow.strand_id == ctx.strand_id,
                MessageRow.position >= (cut.tail_from if cut else 0),
            )
            in_view = {f"r{number}" for number in await session.scalars(shown)}
            in_view |= {part["ref"] for part in cut.parts} if cut else set()
        said = []
        if wanted:
            said.append(
                f"Kept: {', '.join(each.ref for each in wanted)}. That makes about {taken:,} of "
                f"{most:,} tokens. Ask again if you still need it after a while."
            )
        if let_go:
            said.append(
                f"Let go: {', '.join(let_go)}. It leaves when your view is next emptied, and "
                "recall opens it again by the same number."
            )
        given = [each for each in wanted if each.ref not in in_view]
        said += [f"{each.ref}, {each.what}:\n{each.marked}" for each in given]
        return ToolResult("\n\n".join(said), {"kept": [each["ref"] for each in kept]})


def _plain(ref: str) -> str:
    if number := result_number(ref):
        return f"r{number}"
    return in_one_line(re.sub(r"^\s*\[?source\s+(\d+)\]?", r"source \1", ref, flags=re.IGNORECASE))


def _require_known(let_go: list[str], kept: set[str]) -> None:
    """Whoever is told that something has left counts on the room."""
    for name in let_go:
        if name not in kept and not _BY_NUMBER.fullmatch(name):
            raise ToolFailed(
                f"“{name}” is not something you kept. Name a result by its number, such as r40, "
                "or a source, such as source 7."
            )


def _row(found: Found, why: str, step: int) -> JsonDict:
    tokens = text_tokens(found.marked)
    return {"ref": found.ref, "tokens": tokens, "why": why.strip(), "at_step": step, "cuts": 0}


def _require_room(kept: list[JsonDict], wanted: list[Found], most: int, taken: int) -> None:
    if not wanted:
        return
    has = "; ".join(f"{each['ref']}, about {each['tokens']:,} tokens" for each in kept)
    if len(kept) > MOST_KEPT:
        raise ToolFailed(f"At most {MOST_KEPT} things can be kept. Let one go: {has}.")
    if taken > most:
        raise ToolFailed(
            f"That is too much: {has}. At most {most:,} tokens can be kept. Keep a part, such as "
            "source 7: Costs or B: 40-55, or let something go."
        )
