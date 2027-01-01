"""Holding what the agent sets out against the record: every value has a claim, words of a person
or a reason, and how much something counts is the person's word or an assumption."""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ClaimKind, CommandKind
from dobby.core.errors import Invalid
from dobby.evidence.figures import figures, spelled_figures
from dobby.evidence.normalise import normalise
from dobby.evidence.records import ClaimRecord, load_claims
from dobby.sources.said import answered, own_lines, picked, standing, typed
from dobby.store.tables import AskAnswerRow, ClauseRow, CommandRow, JobRow, QuestionRow

from .matter import YES_OR_NO, Criterion, Value, named_in, shown

_SENTENCE = re.compile(r"(?<=[.;!?])\s+|\n+")
_FEWEST_WORDS = 2  # one word, such as "price", is found in any request and says nothing of weight


@dataclass(frozen=True)
class Said:
    text: str
    at: datetime


@dataclass(frozen=True)
class Record:
    """What a choice may rest on."""

    claims: Mapping[int, ClaimRecord]
    said: Sequence[Said]

    def when_said(self, words: str) -> datetime | None:
        """The last time somebody said these words. None: nobody did."""
        wanted = _plain(words)
        if len(wanted.split()) < _FEWEST_WORDS:
            return None
        whole = re.compile(rf"(?<!\w){re.escape(wanted)}(?!\w)")
        return max((e.at for e in self.said if whole.search(_plain(e.text))), default=None)

    def require_basis(
        self, option: str, criterion: Criterion, value: Value, options: Sequence[str]
    ) -> None:
        """`options` are all of them: a figure that belongs to another one is no basis."""
        cell = f"“{criterion.name}” of {option}"
        if value.claim is not None:
            self._require_in_claim(option, criterion, value, options)
        elif not value.reason and not self._in_their_words(option, criterion, value):
            raise Invalid(
                f"{cell} has nothing to rest on. Give the number of the claim that says it, or in "
                "reason why you judge it so. Leave the value out if nobody knows it."
            )

    def behind(self, option: str, value: Value) -> str:
        """The words that a value rests on."""
        if value.claim is not None and (claim := self.claims.get(value.claim)):
            return "\n".join([claim.row.text, *(each.quote for each in claim.evidence)])
        if value.reason:
            return value.reason
        return "\n".join(
            sentence
            for each in self.said
            for sentence in _SENTENCE.split(each.text)
            if named_in(sentence, [option])
        )

    def _require_in_claim(
        self, option: str, criterion: Criterion, value: Value, options: Sequence[str]
    ) -> None:
        cell, number = f"“{criterion.name}” of {option}", value.claim or 0
        claim = self.claims.get(number)
        if claim is None:
            raise Invalid(f"There is no claim c{number}, which {cell} names. Record it with cite.")
        if claim.row.kind == ClaimKind.UNKNOWN:
            raise Invalid(
                f"c{number} says that {cell} is not known. Leave the value out, and it stays "
                "unknown."
            )
        if criterion.unit == YES_OR_NO:
            return
        text = "\n".join([claim.row.text, *(each.quote for each in claim.evidence)])
        if missing := _not_in(value, text):
            raise Invalid(
                f"{cell} is given as {missing}, and c{number} does not say that: "
                f"“{claim.row.text}” Use its figure, or record how you worked yours out."
            )
        if other := _said_of_another(option, value, text, options):
            raise Invalid(
                f"{cell} is given as {shown(value.middle, criterion.unit)}, which c{number} says "
                f"of {other}: “{claim.row.text}” Give each option its own value."
            )

    def _in_their_words(self, option: str, criterion: Criterion, value: Value) -> bool:
        """In a sentence that names the option: "the three offers" says nothing about 3 weeks."""
        if criterion.unit == YES_OR_NO:
            return False
        return any(
            named_in(sentence, [option]) and not _not_in(value, sentence)
            for each in self.said
            for sentence in _SENTENCE.split(each.text)
        )


async def read_record(session: AsyncSession, job: JobRow) -> Record:
    async def rows[Row](table: type[Row]) -> Iterable[Row]:
        return (await session.scalars(select(table).where(table.job_id == job.id))).all()  # ty: ignore

    instructions = [
        each
        for each in await rows(CommandRow)
        if each.kind in (CommandKind.STEER, CommandKind.REVISE)
    ]
    decisions = await rows(AskAnswerRow)
    said = [
        Said(job.request, job.created_at),
        *(Said(each.text, each.at) for each in typed(instructions, decisions)),
        *(Said(picked(each), each.at) for each in standing(instructions, decisions)),
        *(
            Said(f"{each.text} {each.answer}", each.answered_at or each.asked_at)
            for each in answered(await rows(QuestionRow))
        ),
        *(Said(each.text, job.created_at) for each in own_lines(await rows(ClauseRow))),
    ]
    return Record({each.row.number: each for each in await load_claims(session, job.id)}, said)


def _said_of_another(option: str, value: Value, text: str, options: Sequence[str]) -> str:
    """The option that a text gives this value for, when it never gives it for the right one."""
    others = []
    for sentence in _SENTENCE.split(text):
        if not _not_in(value, sentence):
            named = named_in(sentence, options)
            if not named or option in named:
                return ""
            others += named
    return others[0] if others else ""


def gives_limit(words: str, limit: float) -> bool:
    return not _not_in(Value(low=limit, high=limit), words)


def _not_in(value: Value, text: str) -> str:
    """The end of the value that a text does not give."""
    given = [*figures(text), *spelled_figures(text)]
    known = {number for each in given for number in (*each.values, *each.bare)}
    ends = dict.fromkeys(value.ends)
    return next((f"{end:,g}" for end in ends if abs(Decimal(repr(end))) not in known), "")


def _plain(text: str) -> str:
    return normalise(text).text.strip(" .")
