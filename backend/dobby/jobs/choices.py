"""What a person changes about a choice: how much each thing counts for them.

Code works out what comes first then, so nothing of this waits for a model or costs anything. The
text that recommends may say something else afterwards. That is found at once, and shown.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.checks import Checks, Gate
from dobby.choices.matter import Matter
from dobby.choices.reading import ChoiceReader
from dobby.choices.view import as_contract, matter_of
from dobby.choices.wording import LEVEL_WORDS, counts
from dobby.contract import Choice, Importance, ImportanceChange, Person
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.organisation.access import Authority, require_job
from dobby.store.events import EventLog
from dobby.store.job_state import is_final
from dobby.store.session import Database
from dobby.store.tables import ChoiceRow, QuestionRow


class ChoiceChanges:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        checks: Checks,
        gate: Gate,
        reader: ChoiceReader,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._checks = checks
        self._gate = gate
        self._reader = reader

    async def set_importance(
        self, job_id: str, choice_id: str, change: ImportanceChange, person: Person
    ) -> Choice:
        """It is their word from then on: the agent cannot change it, and it stays in every later
        round."""
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            row = await session.get(ChoiceRow, choice_id, populate_existing=True)
            if row is None or row.job_id != job_id:
                raise NotFound("This job has no such choice. Reload the job.")
            now = self._clock.now()
            matter = _with(matter_of(row), change, person, now)
            question = await session.get(QuestionRow, row.question_id) if row.question_id else None
            if question is not None and question.is_open:
                question.replaced_by = row.id  # they have answered it here
            job.updated_at = now
            await store(session, self._events, row, matter, change.criterion, person.name, now)
            has_ended = is_final(job)
        if has_ended:
            await self._checks.measure(job_id)
            await self._gate.reconsider(job_id)
        else:
            await self._checks.plan(job_id)
        return await self._reader.one(job_id, choice_id)


async def take_answer(
    session: AsyncSession, events: EventLog, question: QuestionRow, by: str, at: datetime
) -> None:
    """An answer that the question offered says how much something counts, so it holds at once. Any
    other answer is for the agent to read."""
    row = await session.scalar(select(ChoiceRow).where(ChoiceRow.question_id == question.id))
    if row is None:
        return
    matter = matter_of(row)
    said = (question.answer or "").strip().rstrip(".")
    for criterion in matter.criteria:
        for level in LEVEL_WORDS:
            if said == counts(criterion, level).rstrip("."):
                theirs = matter.with_importance(
                    criterion.name, level, said="", set_by=by, set_at=at
                )
                await store(session, events, row, theirs, criterion.name, by, at)
                return


async def store(
    session: AsyncSession,
    events: EventLog,
    row: ChoiceRow,
    matter: Matter,
    criterion: str,
    by: str,
    at: datetime,
) -> None:
    row.matter, row.changed_at = matter.model_dump(mode="json"), at
    importance = next(each.importance for each in matter.criteria if each.name == criterion)
    data = {
        "id": row.id,
        "number": row.number,
        "criterion": criterion,
        "importance": importance,
        "result": as_contract(row).result,
    }
    await events.append(session, row.job_id, "choice.changed", data, by)


def _with(matter: Matter, change: ImportanceChange, person: Person, at: datetime) -> Matter:
    if matter.of_people:
        raise Conflict("Nobody is ranked here, so nothing counts more or less.")
    if all(each.name != change.criterion for each in matter.criteria):
        raise Conflict("What counts here has changed meanwhile. Reload the job.")
    changed = matter.with_importance(
        change.criterion, change.importance, said="", set_by=person.name, set_at=at
    )
    if all(each.importance == Importance.NONE for each in changed.criteria):
        raise Invalid("Something has to count. Give another one more weight first.")
    return changed
