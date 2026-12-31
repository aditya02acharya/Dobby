"""Writing down what a request says, what is assumed, and what is open: the first brief.

A model reads the request. Whether its words carry a line, and which open point is put to a person,
is decided here by code, so that a guess never passes for something somebody said.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ClauseOrigin, Effect, JobMode, KeptUsed
from dobby.evidence.carried import carried_by
from dobby.jobs.asking import AT_START, Point, asked, guess_in
from dobby.jobs.stated_limits import ReadLimits
from dobby.prompts.schemas import OpenPoint, Triage, WantedClause
from dobby.store.tables import ClauseRow, JobRow, QuestionRow

from .kit import Hold

_MOST_POINTS = 8
_ENFORCED = "The server enforces this limit."
# Nothing but a greeting or thanks, in the languages that Dobby is used in most.
_POLITE = re.compile(
    r"(?:(?:hi|hello|hey|dear|good (?:morning|afternoon|evening)|thanks|thank you|many thanks"
    r"|cheers|please|(?:kind|best|warm) regards"
    r"|hallo|moin|servus|guten (?:tag|morgen|abend)|danke|vielen dank|bitte"
    r"|(?:viele|liebe|beste) grüsse|mit freundlichen grüssen"
    r"|bonjour|bonsoir|salut|merci|cordialement|hola|buenos días|buenas tardes|gracias|saludos"
    r"|ciao|buongiorno|grazie)"
    r"(?: (?:there|all|everyone|team|dobby|again|(?:very|so) much|a lot|in advance|for your help"
    r"|schön|sehr|zusammen|im voraus|beaucoup|d avance|à tous|a todos|muchas|mille))*(?: |$))+"
)


@dataclass(frozen=True)
class Said:
    """The request, with what the person added or answered before anybody had read it."""

    request: str
    added: tuple[tuple[str, str], ...] = ()  # id and words of each instruction
    answered: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        added = (f"Added later: {words}" for _, words in self.added)
        return "\n\n".join([self.request, *added, *self.answered])

    def command_of(self, words: str) -> str | None:
        """The instruction that has these words. None for the request."""
        if not words or said_in(words, self.request):
            return None
        return next((id_ for id_, text in self.added if said_in(words, text)), None)


class Lines:
    """The lines of the brief, in the order in which they get their numbers."""

    def __init__(
        self, session: AsyncSession, job: JobRow, said: Said, rows: list[ClauseRow]
    ) -> None:
        self._session, self._job, self._said = session, job, said
        self.rows = rows
        self.request = said.request

    @classmethod
    async def of(cls, session: AsyncSession, job: JobRow, said: Said) -> Lines:
        """What a person wrote into the brief meanwhile comes first."""
        query = select(ClauseRow).where(ClauseRow.job_id == job.id).order_by(ClauseRow.number)
        return cls(session, job, said, list(await session.scalars(query)))

    def add(self, text: str, origin: ClauseOrigin, *, words: str = "", **more: Any) -> None:
        clause = ClauseRow(
            job_id=self._job.id,
            number=max((clause.number for clause in self.rows), default=0) + 1,
            text=" ".join(text.split()),
            origin=origin,
            words=words,
            command_id=self._said.command_of(words),
            round=self._job.round,
            **more,
        )
        self._session.add(clause)
        self.rows.append(clause)

    def read(self, wanted: WantedClause) -> None:
        """A line that the words of the person do not carry is a guess, whatever the model says."""
        # Some models copy the words into the line and word something else beside it.
        for words in (wanted.words, wanted.text):
            if carried_by(wanted.text, words, self._said.text):
                self.add(
                    wanted.text, ClauseOrigin.READ, words=words, how_checked=wanted.how_checked
                )
                return
        self.add(
            wanted.text,
            ClauseOrigin.ASSUMED,
            how_checked=wanted.how_checked,
            changes=Effect.RESULT,
            why="Nothing in the request says it in these words.",
        )


def add_clauses(
    lines: Lines,
    found: Triage,
    limits: ReadLimits,
    kept: Sequence[KeptUsed],
    points: Sequence[OpenPoint],
) -> None:
    """What the request says, what is kept for all jobs, and what is assumed."""
    wishes = [each for each in found.clauses if each.text and not is_polite(each.words)]
    for wanted in wishes or [whole(lines.request)]:
        lines.read(wanted)
    for each in kept:
        lines.add(each.text, ClauseOrigin.KEPT, required=False, kept_by=each.by)
    for limit, _, _ in limits.kept:
        if line_with(limit.words, lines.rows) is None:
            # Nothing in the result could show that it was kept, so no check asks for it.
            lines.add(
                limit.words,
                ClauseOrigin.READ,
                words=limit.words,
                how_checked=_ENFORCED,
                required=False,
            )
    for point in points:
        if guess := guess_in(point.assumption):
            lines.add(
                guess,
                ClauseOrigin.ASSUMED,
                changes=point.changes,
                why=point.why,
                # The work itself does not show who gets it or what is paid for outside.
                required=point.changes not in (Effect.RECIPIENT, Effect.COST),
            )


def open_points(found: Triage, known: Sequence[QuestionRow]) -> list[OpenPoint]:
    """Those with nothing to assume come first, so that none of them is cut off. What was
    answered for an earlier run of the same work is not open again."""
    asked_before = {_plain(row.text) for row in known}
    named = list[OpenPoint]()
    for each in found.open_points:
        if each.question and _plain(each.question) not in asked_before:
            asked_before.add(_plain(each.question))  # models repeat themselves
            named.append(each)
    return sorted(named, key=lambda each: bool(guess_in(each.assumption)))[:_MOST_POINTS]


async def add_points(
    hold: Hold,
    session: AsyncSession,
    job: JobRow,
    wanted: Sequence[OpenPoint],
    clauses: Sequence[ClauseRow],
    *,
    first: int,
) -> None:
    """What is open, and which of it is put to the person. Numbers begin at `first`."""
    points = [Point(guess_in(each.assumption), each.changes) for each in wanted]
    is_direct = job.mode == JobMode.DIRECT
    chosen = asked(points, already=0, most=AT_START, short_answer=is_direct)
    for number, (each, point, is_asked) in enumerate(
        zip(wanted, points, chosen, strict=True), start=first
    ):
        line = _assumed_line(point.assumption, clauses)
        question = QuestionRow(
            job_id=job.id,
            number=number,
            text=each.question,
            why=each.why,
            options=each.options,
            assumption=point.assumption,
            changes=point.changes,
            clause_id=line.id if line else None,
            asked=is_asked,
            asked_at=hold.kit.clock.now(),
        )
        session.add(question)
        data = {"question_id": question.id, "asked": is_asked, "text": each.question}
        await hold.kit.events.append(session, job.id, "question.asked", data)


def _assumed_line(guess: str, clauses: Sequence[ClauseRow]) -> ClauseRow | None:
    text = " ".join(guess.split())
    return next(
        (c for c in clauses if text and c.origin == ClauseOrigin.ASSUMED and c.text == text), None
    )


def whole(request: str) -> WantedClause:
    """The request itself is the best brief there is when nobody could read lines out of it."""
    return WantedClause(text=request, words=request, how_checked="")


def line_with(words: str, clauses: Sequence[ClauseRow]) -> ClauseRow | None:
    plain = _plain(words)
    # "$5" does not stand in "15 pages".
    within = re.compile(rf"(?<!\d){re.escape(plain)}(?!\d)")
    return next((clause for clause in clauses if within.search(_plain(clause.text))), None)


def is_polite(words: str) -> bool:
    return _POLITE.fullmatch(_plain(words)) is not None


def said_in(words: str, request: str) -> bool:
    return bool(_plain(words)) and _plain(words) in _plain(request)


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))
