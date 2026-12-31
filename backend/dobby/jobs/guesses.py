"""Every assumption a job still rests on. The outcome, the reviewers, an approval, the agent and the
page all read them here, so that a guess has the same words everywhere.

A guess ends when a person says yes, answers or changes the line, or when a claim with the guess as
its text was found in a source and judged supported. An approval, a passed check, a summary or a new
round never ends one.
"""

from collections.abc import Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ClauseOrigin, Effect, Guess, Located, MaterialUse, Support, UseOrigin
from dobby.evidence.normalise import normalise
from dobby.sources.material_rows import Item, items_of
from dobby.sources.quotable import not_quotable
from dobby.store.tables import ClaimRow, ClauseRow, EvidenceRow, QuestionRow

from .asking import WEIGHT

_FOUND = frozenset({Located.EXACT, Located.NORMALISED})
_FOR = {
    MaterialUse.FACTS: "is there for its facts",
    MaterialUse.CHANGE: "is there to be changed",
    MaterialUse.LOOK: "shows how the result should look",
    MaterialUse.FOLLOW: "is there for its facts",  # until a person makes its rules binding
    MaterialUse.BACKGROUND: "is only background",
}

_MAY_BIND = (
    "It may hold rules. Nothing holds the result to them until somebody chooses “Follow its rules”."
)


def open_guesses(
    clauses: Sequence[ClauseRow],
    questions: Sequence[QuestionRow],
    claims: Sequence[ClaimRow],
    evidence: Mapping[str, Sequence[EvidenceRow]],
    materials: Sequence[Item],
) -> list[Guess]:
    """The heaviest first. `evidence` is by claim. A point about a line and that line count once,
    in the words of the point, because those are the later ones."""
    taken_out = {clause.id for clause in clauses if not clause.active}
    guesses = [
        Guess(
            ref=f"p{point.number}",
            text=point.assumption,
            why=point.why,
            changes=point.changes,
            question_id=point.id,
            clause_id=point.clause_id,
        )
        for point in questions
        if point.is_open and point.assumption and point.clause_id not in taken_out
    ]
    in_a_point = {guess.clause_id for guess in guesses}
    in_a_point |= {
        point.clause_id for point in questions if point.answer and point.replaced_by is None
    }
    guesses += [
        Guess(
            ref=f"line {line.number}",
            text=line.text,
            why=line.why,
            changes=line.changes or Effect.RESULT,
            clause_id=line.id,
        )
        for line in clauses
        if line.origin == ClauseOrigin.ASSUMED
        and line.active
        and not line.changed_by
        and line.id not in in_a_point
    ]
    guesses += [
        Guess(
            ref=item.letter,
            text=f"“{item.name}” {_FOR[item.row.use]}.",
            why=_MAY_BIND if item.row.use == MaterialUse.FOLLOW else "",
            changes=Effect.RESULT,
        )
        for item in materials
        if item.row.use_origin == UseOrigin.INFERRED
    ]
    shown = {_plain(claim.text) for claim in claims if _is_shown(evidence.get(claim.id, ()))}
    still_open = [guess for guess in guesses if _plain(guess.text) not in shown]
    return sorted(still_open, key=lambda guess: WEIGHT[guess.changes])


def told(guesses: Sequence[Guess], most: int = 3) -> tuple[list[str], int]:
    """A sentence or two for each of the first ones, and how many there are besides."""
    sentences = [f"Dobby assumed: {_sentence(each.text)} {each.why}" for each in guesses[:most]]
    return [sentence.strip() for sentence in sentences], max(0, len(guesses) - most)


async def guesses_of(session: AsyncSession, job_id: str) -> list[Guess]:
    """For whoever has not loaded the records of the job."""
    clauses = await session.scalars(
        select(ClauseRow).where(ClauseRow.job_id == job_id).order_by(ClauseRow.number)
    )
    questions = await session.scalars(
        select(QuestionRow).where(QuestionRow.job_id == job_id).order_by(QuestionRow.number)
    )
    claims = (await session.scalars(select(ClaimRow).where(ClaimRow.job_id == job_id))).all()
    evidence: dict[str, list[EvidenceRow]] = {claim.id: [] for claim in claims}
    barred = await not_quotable(session, job_id)
    for row in await session.scalars(select(EvidenceRow).where(EvidenceRow.claim_id.in_(evidence))):
        if row.source_id not in barred:
            evidence[row.claim_id].append(row)
    materials = await items_of(session, job_id)
    return open_guesses(clauses.all(), questions.all(), claims, evidence, materials)


def _is_shown(passages: Sequence[EvidenceRow]) -> bool:
    judged = {row.support for row in passages if row.located in _FOUND}
    return Support.SUPPORTED in judged and Support.CONTRADICTED not in judged


def _plain(text: str) -> str:
    return normalise(text).text.strip(" .")


def _sentence(text: str) -> str:
    text = " ".join(text.split())
    return text if text.endswith((".", "!", "?", "…")) else f"{text}."
