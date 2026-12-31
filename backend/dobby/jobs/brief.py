"""What a person changes about the agreement: its lines, and answers to the agent's questions.

The agent has no way to do any of this, which is why a line it dislikes cannot disappear.
"""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.checks import Checks, Gate
from dobby.contract import (
    Brief,
    ClauseEdit,
    ClauseOrigin,
    JobStatus,
    MaterialIn,
    Person,
    Question,
    SaidLater,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.organisation.access import Authority, require_job
from dobby.sources.materials import Materials
from dobby.standing.answers import keep
from dobby.store.events import EventLog
from dobby.store.job_state import is_final, move
from dobby.store.session import Database
from dobby.store.tables import ClauseRow, DecisionRow, JobRow, QuestionRow

from .accepted import accept_no_longer
from .agreement import add_version, points_about, points_stand_again, read_brief
from .choices import take_answer


class Briefs:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        checks: Checks,
        materials: Materials,
        gate: Gate,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._checks = checks
        self._materials = materials
        self._gate = gate

    async def add(self, job_id: str, edit: ClauseEdit, person: Person) -> Brief:
        text = _wording(edit)
        if text is None:
            raise Invalid("Say what the new line requires.")
        async with self._database.session() as session:
            job = await self._editable(session, job_id, person)
            last = await session.scalar(
                select(func.max(ClauseRow.number)).where(ClauseRow.job_id == job_id)
            )
            clause = ClauseRow(
                job_id=job_id,
                number=(last or 0) + 1,
                text=text,
                origin=ClauseOrigin.WRITTEN,
                required=edit.required is not False,
                round=job.round,
            )
            session.add(clause)
            brief = await self._new_version(session, job, person, clause, ["added"])
        await self._checks.plan(job_id)
        return brief

    async def edit(self, job_id: str, clause_id: str, edit: ClauseEdit, person: Person) -> Brief:
        text = _wording(edit)
        async with self._database.session() as session:
            job = await self._editable(session, job_id, person, only_says_so=_only_says_so(edit))
            clause = await session.scalar(
                select(ClauseRow).where(ClauseRow.id == clause_id, ClauseRow.job_id == job_id)
            )
            if clause is None:
                raise NotFound("That line is no longer part of the brief. Reload the job.")
            was_assumed = clause.origin == ClauseOrigin.ASSUMED
            changes = _change(clause, edit, text)
            if not changes:
                return await read_brief(session, job_id)
            if was_assumed and clause.origin != ClauseOrigin.ASSUMED:
                await self._settle_guesses(session, job, clause, person)
            if edit.unchanged_by and "left as it was" in changes:
                await points_stand_again(session, clause, [edit.unchanged_by])
            if {"withdrawn", "restored"} & set(changes):
                await self._note_its_limits(session, job, clause, person)
                await self._follow_with_questions(session, job, clause, person)
            elif "reworded" in changes:
                await accept_no_longer(session, [clause.id])
                await self._say_that_limits_stay(session, job, clause)
            brief = await self._new_version(session, job, person, clause, changes)
            has_ended = is_final(job)
        if has_ended:
            # It no longer calls this a guess. A line that was judged with words that do not
            # concern it has to be judged again: "in English" may have been met in French.
            await self._gate.reconsider(job_id)
        elif changes != ["confirmed"]:  # the same words, so whatever was checked still holds
            await self._checks.plan(job_id)
        return brief

    async def answer(
        self,
        job_id: str,
        question_id: str,
        answer: str,
        person: Person,
        materials: Sequence[MaterialIn] = (),
        *,
        for_later_runs: bool = False,
    ) -> Question:
        """The guess itself is a yes: it settles the guess and changes nothing else. Any other
        answer is new work, like an instruction."""
        text = answer.strip()
        if not text:
            raise Invalid("The answer is empty.")
        if for_later_runs and materials:
            raise Invalid(
                "Later runs would not have the file that comes with this answer. Say it in words, "
                "or let it count for this run only."
            )
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            question = await session.scalar(
                select(QuestionRow).where(
                    QuestionRow.id == question_id, QuestionRow.job_id == job_id
                )
            )
            if question is None:
                raise NotFound("There is no such question.")
            if question.replaced_by is not None:
                raise Conflict("This question no longer stands as it was. Reload the job.")
            if question.answer is not None:
                raise Conflict(
                    f"{question.answered_by} already answered this. Send an instruction to change "
                    "the answer.",
                    answer=question.answer,
                )
            agreed = _is_yes(text, question.assumption) and not materials
            has_ended = is_final(job)
            if has_ended and not agreed:
                raise Conflict("This job has ended. Go on with this job to change it.")
            now = self._clock.now()
            question.answer, question.agreed = text, agreed
            question.answered_by, question.answered_at = person.name, now
            if for_later_runs:
                await keep(session, job, question, person, now)
            job.updated_at = now
            await self._materials.add(session, job, materials, person)
            data = {"question_id": question_id}
            await self._events.append(session, job_id, "question.answered", data, person.name)
            await self._carry_to_the_line(session, job, question, person)
            await take_answer(session, self._events, question, person.name, now)
            await session.flush()
            await self._go_on(session, job, person)
            result = Question.model_validate(question)
        if has_ended:
            await self._gate.reconsider(job_id)
        return result

    async def _carry_to_the_line(
        self, session: AsyncSession, job: JobRow, question: QuestionRow, person: Person
    ) -> None:
        """A yes makes the assumed line theirs. Another answer stands beside the line, which keeps
        its text: the words count more, and a person can reword it."""
        clause = await session.get(ClauseRow, question.clause_id) if question.clause_id else None
        if clause is None or not clause.active:
            return
        if question.agreed:
            if clause.origin == ClauseOrigin.ASSUMED:
                clause.origin = ClauseOrigin.CONFIRMED
                await self._new_version(session, job, person, clause, ["confirmed"])
            return
        words = f"{question.text} {question.answer}"
        later = SaidLater(command_id=question.id, words=words)
        clause.changed_by = [*clause.changed_by, later.model_dump(mode="json")]
        await accept_no_longer(session, [clause.id])
        await self._new_version(session, job, person, clause, ["changed by an answer"])

    async def _go_on(self, session: AsyncSession, job: JobRow, person: Person) -> None:
        if job.waiting_for == "question" and not await awaits_answer(session, job.id):
            now = self._clock.now()
            await move(session, self._events, job, JobStatus.QUEUED, at=now, actor=person.name)

    async def _settle_guesses(
        self, session: AsyncSession, job: JobRow, clause: ClauseRow, person: Person
    ) -> None:
        """A yes to an assumed line, or other words for it, also answers what was guessed about it.
        A question with nothing to assume goes on waiting: they may only have mended a word."""
        for point in await points_about(session, clause):
            if point.is_open and not point.is_awaited:
                point.answer, point.agreed = clause.text, _is_yes(clause.text, point.assumption)
                point.answered_by, point.answered_at = person.name, self._clock.now()
                data = {"question_id": point.id}
                await self._events.append(session, job.id, "question.answered", data, person.name)

    async def _follow_with_questions(
        self, session: AsyncSession, job: JobRow, clause: ClauseRow, person: Person
    ) -> None:
        """Nobody need answer a question about a line that was taken out. It stands again with the
        line. Until then the line itself is noted as what the question gave way to."""
        for point in await points_about(session, clause):
            if not clause.active and point.is_open:
                point.replaced_by = clause.id
            elif clause.active and point.replaced_by == clause.id:
                point.replaced_by = None
        await session.flush()
        await self._go_on(session, job, person)

    async def _editable(
        self, session: AsyncSession, job_id: str, person: Person, *, only_says_so: bool = False
    ) -> JobRow:
        job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
        if is_final(job) and not only_says_so:
            raise Conflict(
                "This job has ended, and its result was checked against this brief. Send a "
                "revision to change what it should do."
            )
        return job

    async def _say_that_limits_stay(
        self, session: AsyncSession, job: JobRow, clause: ClauseRow
    ) -> None:
        """Only the agent can read a new amount out of the words, and it may read it wrong."""
        if not _limits_set_by(job, clause):
            return
        text = f"The limit that line {clause.number} set stays as it was."
        why = "New words do not change it. Change it under Limits, or withdraw the line."
        now = self._clock.now()
        session.add(DecisionRow(job_id=job.id, text=text, rationale=why, by="engine", at=now))
        await self._events.append(session, job.id, "decision", {"text": text})

    async def _note_its_limits(
        self, session: AsyncSession, job: JobRow, clause: ClauseRow, person: Person
    ) -> None:
        """A limit that this line sets applies only while the line does (see `actions.policy`)."""
        if fields := _limits_set_by(job, clause):
            data = {"fields": fields, "clause_id": clause.id}
            await self._events.append(session, job.id, "limits.changed", data, person.name)
            if job.waiting_for == "limit":
                now = self._clock.now()
                await move(session, self._events, job, JobStatus.QUEUED, at=now, actor=person.name)

    async def _new_version(
        self,
        session: AsyncSession,
        job: JobRow,
        person: Person,
        clause: ClauseRow,
        changes: list[str],
    ) -> Brief:
        data = {"clause_id": clause.id, "number": clause.number, "changes": changes}
        now, note = self._clock.now(), _note(clause, changes)
        # A yes changes no words, so it is no news: nobody has to look at the work again for it.
        known = changes == ["confirmed"]
        return await add_version(
            session, self._events, job, person.name, now, note, data, known=known
        )


def _limits_set_by(job: JobRow, clause: ClauseRow) -> list[str]:
    return [limit["field"] for limit in job.brief_limits if limit.get("clause_id") == clause.id]


def _is_yes(answer: str, assumption: str) -> bool:
    """The page sends the guess itself. A full stop more or less is the same answer."""
    given, guessed = (" ".join(each.split()).rstrip(" .") for each in (answer, assumption))
    return bool(guessed) and given == guessed


def _only_says_so(edit: ClauseEdit) -> bool:
    """Whether it changes nothing that a result was checked against."""
    return (edit.text, edit.required, edit.active) == (None, None, None)


def _wording(edit: ClauseEdit) -> str | None:
    if edit.text is None:
        return None
    text = " ".join(edit.text.split())
    if not text:
        raise Invalid("A line needs words. Withdraw it if it should no longer apply.")
    return text


def _change(clause: ClauseRow, edit: ClauseEdit, text: str | None) -> list[str]:
    """Apply the edit and name what it did. Empty when everything already was that way."""
    changes = []
    if text is not None and text != clause.text:
        clause.text, clause.origin = text, ClauseOrigin.WRITTEN
        clause.changed_by = []  # they have put it into the line, or decided against it
        changes.append("reworded")
    elif edit.confirm and _is_dobbys_reading(clause):
        clause.origin = ClauseOrigin.CONFIRMED
        changes.append("confirmed")
    if any(each["command_id"] == edit.unchanged_by for each in clause.changed_by):
        clause.changed_by = [
            each for each in clause.changed_by if each["command_id"] != edit.unchanged_by
        ]
        changes.append("left as it was")
    if edit.required is not None and edit.required != clause.required:
        clause.required = edit.required
        changes.append("made required" if edit.required else "made optional")
    if edit.active is not None and edit.active != clause.active:
        clause.active = edit.active
        changes.append("restored" if edit.active else "withdrawn")
    return changes


def _is_dobbys_reading(clause: ClauseRow) -> bool:
    """Whether there is something to say yes to: a guess, or a line made from later words."""
    read_later = clause.origin == ClauseOrigin.READ and clause.command_id is not None
    return clause.origin == ClauseOrigin.ASSUMED or read_later


def _note(clause: ClauseRow, changes: list[str]) -> str:
    return f"Line {clause.number} {' and '.join(changes)}."


async def awaits_answer(session: AsyncSession, job_id: str) -> bool:
    """Whether a point is open about which there is nothing to assume."""
    questions = await session.scalars(
        select(QuestionRow).where(QuestionRow.job_id == job_id, QuestionRow.answer.is_(None))
    )
    return any(question.is_awaited for question in questions)
