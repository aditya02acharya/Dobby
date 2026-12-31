"""Recording a choice that the agent sets out, and asking the person the one thing that matters."""

from collections.abc import Collection, Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Choice, ClaimKind, Effect
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, NotFound
from dobby.evidence import Evidences
from dobby.jobs.asking import LATER, Point, asked
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ChoiceRow, JobRow, QuestionRow

from .basis import read_record
from .drafting import Draft, checked, keep_what_people_set, same
from .matter import Matter
from .swaying import Shift, Swaying
from .view import as_contract, matter_of
from .weighing import Weighed
from .wording import counts, if_it_counted


class Choices:
    def __init__(
        self, database: Database, events: EventLog, clock: Clock, evidences: Evidences
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._evidences = evidences

    async def set_out(
        self, job_id: str, draft: Draft, *, number: int = 0, strand_id: str | None = None
    ) -> tuple[Choice, int]:
        """The choice, and the number of the claim that marks the sentence that recommends.

        `number` names the choice that this one takes the place of. The same question asked again
        is the same choice too. What a person has said counts on the page stays as they set it.
        """
        async with self._database.session() as session:
            job = await session.get_one(JobRow, job_id)
            record = await read_record(session, job)
            earlier = await _earlier(session, job_id, number, draft)
        matter = checked(draft, record, matter_of(earlier) if earlier else None)
        claim = await self._evidences.claim(
            job_id,
            f"“{matter.question}”: the options, weighed by what counts for the choice",
            ClaimKind.INTERPRETATION,
            working=_table_in_words(matter),
            inputs=_claims_in(matter),
            strand_id=strand_id,
        )
        async with self._database.session() as session:
            # Calls of one step run side by side. With the job locked, each gets its own number.
            await session.get_one(JobRow, job_id, with_for_update={"key_share": True})
            row = await _earlier(session, job_id, number, draft)
            now = self._clock.now()
            if row is None:
                last = await session.scalar(
                    select(func.max(ChoiceRow.number)).where(ChoiceRow.job_id == job_id)
                )
                row = ChoiceRow(
                    job_id=job_id,
                    number=(last or 0) + 1,
                    matter={},
                    claim_number=claim.number,
                    changed_at=now,
                )
                session.add(row)
            elif earlier is None or row.changed_at != earlier.changed_at:
                # A person has set something on the page since this was read.
                matter = keep_what_people_set(matter, matter_of(row), record)
            row.matter, row.claim_number = matter.model_dump(mode="json"), claim.number
            row.changed_at = now
            await self._ask(session, row, matter)
            await session.flush()
            choice = as_contract(row)
            data = {
                "id": row.id,
                "number": row.number,
                "question": matter.question,
                "result": choice.result,
            }
            await self._events.append(session, job_id, "choice.weighed", data, "agent")
        return choice, claim.number

    async def _ask(self, session: AsyncSession, row: ChoiceRow, matter: Matter) -> None:
        """Only what changes the result is asked, as one question, and only once."""
        query = select(QuestionRow).where(QuestionRow.job_id == row.job_id)
        points = (await session.scalars(query)).all()
        known = next((each for each in points if each.id == row.question_id), None)
        if known is not None and known.answer is not None:
            return
        shift = None if matter.of_people else Swaying(Weighed(matter)).guessed
        if shift is not None and known is not None and known.is_open and _asks(known, shift):
            return
        if known is not None and known.is_open:
            known.replaced_by = row.id
            row.question_id = None
        if shift is None:
            return
        waiting = [each for each in points if each.is_open and each.asked and each.assumption]
        assumption = counts(shift.criterion, shift.criterion.importance)
        [put_to_person] = asked(
            [Point(assumption, Effect.RESULT)],
            already=len(waiting),
            most=LATER,
            short_answer=False,
        )
        point = QuestionRow(
            job_id=row.job_id,
            number=max((each.number for each in points), default=0) + 1,
            text=_question(matter, shift),
            why=if_it_counted(shift),
            options=[counts(shift.criterion, shift.to)],
            assumption=assumption,
            changes=Effect.RESULT,
            asked=put_to_person,
            asked_at=self._clock.now(),
        )
        session.add(point)
        row.question_id = point.id
        data = {"question_id": point.id, "asked": put_to_person, "text": point.text}
        await self._events.append(session, row.job_id, "question.asked", data, "agent")


def _question(matter: Matter, shift: Shift) -> str:
    return f"“{matter.question}”: how much does {shift.criterion.name} count for you?"


def _asks(point: QuestionRow, shift: Shift) -> bool:
    return point.assumption == counts(
        shift.criterion, shift.criterion.importance
    ) and point.options == [counts(shift.criterion, shift.to)]


async def _earlier(
    session: AsyncSession, job_id: str, number: int, draft: Draft
) -> ChoiceRow | None:
    rows = (await session.scalars(select(ChoiceRow).where(ChoiceRow.job_id == job_id))).all()
    if number:
        if found := next((each for each in rows if each.number == number), None):
            return found
        if number == _next(rows):
            return None
        raise NotFound(f"There is no choice {number}. Leave the number out for a new one.")
    if found := next(
        (each for each in rows if same(matter_of(each).question, draft.question)), None
    ):
        return found
    if alike := next((each for each in rows if _same_options(each, draft.options)), None):
        raise Invalid(
            f"Choice {alike.number}, “{matter_of(alike).question}”, has the same options. Give "
            f"choice: {alike.number} if this is the same decision, or choice: {_next(rows)} if "
            "it is another."
        )
    return None


def _next(rows: Sequence[ChoiceRow]) -> int:
    return max((each.number for each in rows), default=0) + 1


def _same_options(row: ChoiceRow, options: Collection[str]) -> bool:
    before = [each.name for each in matter_of(row).options]
    return len(before) == len(options) and all(any(same(a, b) for b in options) for a in before)


def _claims_in(matter: Matter) -> list[int]:
    found = [value.claim for option in matter.options for value in option.values if value.claim]
    return list(dict.fromkeys(found))


def _table_in_words(matter: Matter) -> str:
    """What a reader finds behind the marker, and what figures beside it are held against."""
    return "\n".join(
        f"{option.name}: "
        + "; ".join(
            f"{criterion.name} {value.in_words(criterion.unit) or 'not known'}"
            for criterion, value in zip(matter.criteria, option.values, strict=True)
        )
        for option in matter.options
    )
