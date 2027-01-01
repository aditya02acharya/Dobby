"""Answers that also hold for later runs, so that nobody is asked the same thing every morning."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Effect, KeptAnswer, Person
from dobby.core.errors import Invalid, NotFound
from dobby.store.tables import JobRow, QuestionRow, StandingWorkRow
from dobby.store.tables.base import JsonDict

from .records import require_standing


async def keep(
    session: AsyncSession, job: JobRow, question: str, answer: str, person: Person, at: datetime
) -> list[JsonDict]:
    """In the transaction of the answer. The same question again replaces what was said before.
    Returns what was kept until now."""
    if job.standing_id is None:
        raise Invalid("This job is not part of work that repeats, so there are no later runs.")
    row = await require_standing(session, person, job.standing_id, change=True)
    before = row.answers
    said = KeptAnswer(question=question, answer=answer, by=person.name, at=at)
    others = [each for each in row.answers if _plain(each["question"]) != _plain(said.question)]
    row.answers = [*others, said.model_dump(mode="json")]
    return before


async def take_back(
    session: AsyncSession, job: JobRow, question: str, before: Sequence[JsonDict], person: Person
) -> None:
    """`before` is what `keep` returned. What was said about other questions since then stays."""
    if job.standing_id is None:
        return
    row = await require_standing(session, person, job.standing_id, change=True)
    others = [each for each in row.answers if _plain(each["question"]) != _plain(question)]
    row.answers = [
        *others,
        *(each for each in before if _plain(each["question"]) == _plain(question)),
    ]


def forget(row: StandingWorkRow, question: str) -> None:
    """By the question it answers, because an old page may show them in another order."""
    left = [each for each in row.answers if _plain(each["question"]) != _plain(question)]
    if len(left) == len(row.answers):
        raise NotFound("That answer is not kept any more. Reload the page.")
    row.answers = left


def give(session: AsyncSession, row: StandingWorkRow, job: JobRow) -> None:
    """The new run knows them from the start, as questions that somebody has answered."""
    for number, each in enumerate(map(KeptAnswer.model_validate, row.answers), start=1):
        session.add(
            QuestionRow(
                job_id=job.id,
                number=number,
                text=each.question,
                why="",
                changes=Effect.RESULT,
                asked=True,
                answer=each.answer,
                answered_by=each.by,
                asked_at=each.at,
                answered_at=each.at,
            )
        )


def _plain(question: str) -> str:
    return " ".join(question.split()).casefold()
