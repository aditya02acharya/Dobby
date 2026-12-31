"""Finding a passage in everything a job has recorded, by words.

No index and no model: each word counts for as much as it is rare, and among equals the newest
comes first. An assistant only finds its own steps, and what the job has recorded for everybody.
"""

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import (
    Integer,
    Select,
    Text,
    cast,
    func,
    literal,
    null,
    select,
    union_all,
)
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import StrandRole
from dobby.sources.quotable import withdrawn
from dobby.store.tables import (
    CheckRow,
    ClaimRow,
    CommandRow,
    DecisionRow,
    FactRow,
    MessageKind,
    MessageRow,
    NoteRow,
    QuestionRow,
    StrandRow,
    ToolCallRow,
)

from .base import ToolContext

AT_ONCE = 10  # passages
_LENGTH = 600  # characters of one
_BEFORE = 80  # of them before the first word
_MOST_WORDS = 12
_MOST_PLACES = 400  # of the words in one text, when its best passage is looked for
_SHORTEST = 3  # letters
_USUAL = frozenset((
    "the", "and", "for", "with", "that", "this", "was", "were", "are", "has", "have", "had", "not",
    "any", "its", "from", "what", "which", "who", "how", "der", "die", "das", "und", "für", "mit",
    "ist", "war", "sind", "den", "dem", "des", "ein", "eine", "nicht", "von",
))  # fmt: skip


@dataclass(frozen=True)
class Passage:
    ref: str  # "r417", or what to call it when it has no number
    kind: str
    step: int | None
    about: str
    text: str
    start: int  # in the whole text
    whole: bool


@dataclass(frozen=True)
class Hits:
    passages: Sequence[Passage]
    total: int  # texts that have one of the words


def words_in(text: str) -> list[str]:
    found = dict.fromkeys(re.findall(r"\w+", text.lower()))
    long = [word for word in found if len(word) >= _SHORTEST or word.isdigit()]
    return [word for word in long if word not in _USUAL][:_MOST_WORDS]


async def search(
    session: AsyncSession,
    ctx: ToolContext,
    words: Sequence[str],
    *,
    skip: int = 0,
) -> Hits:
    gone = await withdrawn(session, ctx.job_id)
    every = union_all(*_texts(ctx, gone)).subquery()
    # Unpacking the texts and lowering them takes nearly all of the time. The offset, of nothing,
    # keeps Postgres from putting that expression into the search for each of the words.
    lowered = (
        select(every.c.kind, every.c.id, every.c.at, func.lower(every.c.text).label("text"))
        .offset(0)
        .subquery()
    )
    has = [(func.strpos(lowered.c.text, word) > 0).label(f"w{n}") for n, word in enumerate(words)]
    texts = (await session.execute(select(lowered.c.kind, lowered.c.id, lowered.c.at, *has))).all()
    total, rows = len(texts), [row for row in texts if any(row[3:])]
    weight = [
        math.log(1 + total / count) if (count := sum(row[3 + at] for row in rows)) else 0
        for at in range(len(words))
    ]
    scored = [
        (sum(w for at, w in enumerate(weight) if row[3 + at]), row.at, row.kind, row.id)
        for row in rows
    ]
    best = sorted(scored, reverse=True)[skip : skip + AT_ONCE]
    ids = [key for *_, key in best]
    found = {
        (row.kind, row.id): row
        for row in await session.execute(select(every).where(every.c.id.in_(ids)))
    }
    by_word = dict(zip(words, weight, strict=True))
    return Hits([_passage(found[kind, key], by_word) for *_, kind, key in best], len(rows))


def _passage(row: Any, words: dict[str, float]) -> Passage:
    start = _best_place(row.text, words)
    end = start + _LENGTH
    whole = start == 0 and end >= len(row.text)
    return Passage(row.ref, row.kind, row.step, row.about, row.text[start:end], start, whole)


def _best_place(text: str, words: dict[str, float]) -> int:
    """Where the passage starts in which the words weigh most."""
    lowered = text.lower()
    places = sorted(
        (at.start(), word)
        for word in words
        for at, _ in zip(re.finditer(re.escape(word), lowered), range(_MOST_PLACES), strict=False)
    )
    best, best_score = 0, 0.0
    for index, (start, _) in enumerate(places):
        near = {word for at, word in places[index : index + 60] if at < start + _LENGTH - _BEFORE}
        score = sum(words[word] for word in near)
        if score > best_score:
            best, best_score = start, score
    if len(text) <= _LENGTH:
        return 0
    start = max(0, best - _BEFORE)
    return text.find(" ", start, best) + 1 or start if start else 0


def _texts(ctx: ToolContext, gone: Iterable[str]) -> list[Select[Any]]:
    """What is searched, without the results that are in `gone`. Every text has the same columns."""
    call, said = ToolCallRow, MessageRow
    is_lead = ctx.role == StrandRole.LEAD

    def of(
        kind: str, table: Any, ref: Any, text: Any, at: Any, *where: Any, step: Any = None,
        about: Any = "",
    ) -> Select[Any]:  # fmt: skip
        return select(
            literal(kind).label("kind"),
            table.id.label("id"),
            cast(ref, Text).label("ref"),
            cast(null() if step is None else step, Integer).label("step"),
            cast(about, Text).label("about"),
            text.label("text"),
            at.label("at"),
        ).where(table.job_id == ctx.job_id, *where)

    own = [] if is_lead else [call.strand_id == ctx.strand_id]
    mine = CommandRow.strand_id.is_(None) | (CommandRow.strand_id == ctx.strand_id)
    answer = QuestionRow.text + " " + func.coalesce(QuestionRow.answer, QuestionRow.assumption)
    fact = FactRow.key + ": " + FactRow.value + " " + FactRow.unit
    texts = [
        of(
            "results", call, literal("r") + cast(call.number, Text), call.result,
            func.coalesce(call.finished_at, func.now()), call.result != "",
            call.tool.not_in(("recall", "keep_in_view")),
            call.number.not_in([int(ref[1:]) for ref in gone if ref.startswith("r")]), *own,
            step=call.step, about=call.tool + " " + call.about,
        ),
        of(
            "said", said, literal("you said"), said.raw["content"].as_string(), said.created_at,
            said.strand_id == ctx.strand_id, said.kind == MessageKind.SAID,
            func.coalesce(said.raw["content"].as_string(), "") != "", step=said.step,
        ),
        of(
            "instructions", CommandRow, literal("i") + cast(CommandRow.number, Text),
            CommandRow.text, CommandRow.at, CommandRow.text != "", *([] if is_lead else [mine]),
        ),
        of(
            "answers", QuestionRow, literal("p") + cast(QuestionRow.number, Text), answer,
            func.coalesce(QuestionRow.answered_at, QuestionRow.asked_at),
        ),
        of(
            "claims", ClaimRow, literal("c") + cast(ClaimRow.number, Text), ClaimRow.text,
            ClaimRow.created_at,
        ),
        of("facts", FactRow, literal("facts"), fact, FactRow.changed_at),
        of(
            "decisions", DecisionRow, literal("decisions"),
            DecisionRow.text + " " + DecisionRow.rationale, DecisionRow.at,
        ),
        of(
            "checks", CheckRow, literal("checks"), CheckRow.name + ": " + CheckRow.summary,
            CheckRow.created_at, CheckRow.summary != "",
        ),
        of(
            "notes", NoteRow, literal("notes"), NoteRow.text, NoteRow.created_at,
            NoteRow.strand_id == ctx.strand_id,
        ),
    ]  # fmt: skip
    if is_lead:
        ended = func.coalesce(StrandRow.finished_at, StrandRow.created_at)
        reports = of(
            "reports", StrandRow, StrandRow.id, StrandRow.result, ended, StrandRow.result != "",
            about=StrandRow.title,
        )  # fmt: skip
        texts.append(reports)
    return texts
