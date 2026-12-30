"""What a person changes about the agreement: its lines, and answers to the agent's questions.

The agent has no way to do any of this, which is why a line it dislikes cannot disappear.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.checks import Checks
from dobby.contract import (
    Brief,
    Clause,
    ClauseEdit,
    ClauseOrigin,
    JobStatus,
    MaterialIn,
    Person,
    Phase,
    Question,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.organisation.access import Authority, require_job
from dobby.sources.materials import Materials
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import BriefRow, ClauseRow, DecisionRow, JobRow, QuestionRow

from .state import is_final, move

_BEFORE_WORK = frozenset({Phase.TRIAGE, Phase.BRIEF})


class Briefs:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        checks: Checks,
        materials: Materials,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._checks = checks
        self._materials = materials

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
                origin=_origin(job),
                required=edit.required is not False,
            )
            session.add(clause)
            brief = await self._new_version(session, job, person, clause, ["added"])
        await self._checks.plan(job_id)
        return brief

    async def edit(self, job_id: str, clause_id: str, edit: ClauseEdit, person: Person) -> Brief:
        text = _wording(edit)
        async with self._database.session() as session:
            job = await self._editable(session, job_id, person)
            clause = await session.scalar(
                select(ClauseRow).where(ClauseRow.id == clause_id, ClauseRow.job_id == job_id)
            )
            if clause is None:
                raise NotFound("That line is no longer part of the brief. Reload the job.")
            changes = _change(job, clause, edit, text)
            if not changes:
                return await read_brief(session, job_id)
            if {"withdrawn", "restored"} & set(changes):
                await self._note_its_limits(session, job, clause, person)
            elif "reworded" in changes and _limits_set_by(job, clause):
                # Only the agent can read a new amount out of the words, and it may read it wrong.
                text = f"The limit that line {clause.number} set stays as it was."
                why = "New words do not change it. Change it under Limits, or withdraw the line."
                now = self._clock.now()
                session.add(
                    DecisionRow(job_id=job_id, text=text, rationale=why, by="engine", at=now)
                )
                await self._events.append(session, job_id, "decision", {"text": text})
            brief = await self._new_version(session, job, person, clause, changes)
        if changes != ["confirmed"]:  # the same words, so whatever was checked still holds
            await self._checks.plan(job_id)
        return brief

    async def answer(
        self,
        job_id: str,
        question_id: str,
        answer: str,
        person: Person,
        materials: Sequence[MaterialIn] = (),
    ) -> Question:
        text = answer.strip()
        if not text:
            raise Invalid("The answer is empty.")
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            question = await session.scalar(
                select(QuestionRow).where(
                    QuestionRow.id == question_id, QuestionRow.job_id == job_id
                )
            )
            if question is None:
                raise NotFound("There is no such question.")
            if is_final(job):
                raise Conflict("This job has ended. Send a revision with what you want to add.")
            if question.answer is not None:
                raise Conflict(
                    f"{question.answered_by} already answered this. Send an instruction to change "
                    "the answer.",
                    answer=question.answer,
                )
            now = self._clock.now()
            question.answer = text
            question.answered_by, question.answered_at = person.name, now
            job.updated_at = now
            await self._materials.add(session, job, materials, person)
            data = {"question_id": question_id}
            await self._events.append(session, job_id, "question.answered", data, person.name)
            await session.flush()
            if job.waiting_for == "question" and not await _still_blocked(session, job_id):
                await move(session, self._events, job, JobStatus.QUEUED, at=now, actor=person.name)
            return Question.model_validate(question)

    async def _editable(self, session: AsyncSession, job_id: str, person: Person) -> JobRow:
        job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
        if is_final(job):
            raise Conflict(
                "This job has ended, and its result was checked against this brief. Send a "
                "revision to change what it should do."
            )
        return job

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
        now = self._clock.now()
        await session.flush()
        brief = await read_brief(session, job.id)
        brief.version += 1
        session.add(_version_row(job.id, brief, person.name, now, _note(clause, changes)))
        job.updated_at = now
        data: dict[str, Any] = {
            "version": brief.version,
            "clause_id": clause.id,
            "number": clause.number,
            "changes": changes,
        }
        await self._events.append(session, job.id, "brief.changed", data, person.name)
        return brief


async def read_brief(session: AsyncSession, job_id: str) -> Brief:
    """The newest version's purpose with the lines as they stand. Version 0 is not agreed yet."""
    row = await session.scalar(
        select(BriefRow).where(BriefRow.job_id == job_id).order_by(BriefRow.version.desc()).limit(1)
    )
    clauses = await session.scalars(
        select(ClauseRow).where(ClauseRow.job_id == job_id).order_by(ClauseRow.number)
    )
    brief = Brief(clauses=[Clause.model_validate(clause) for clause in clauses])
    if row is not None:
        brief.version = row.version
        brief.purpose, brief.audience, brief.success = row.purpose, row.audience, row.success
    return brief


def _version_row(job_id: str, brief: Brief, author: str, at: datetime, note: str) -> BriefRow:
    return BriefRow(
        job_id=job_id,
        version=brief.version,
        purpose=brief.purpose,
        audience=brief.audience,
        success=brief.success,
        clauses=[clause.model_dump(mode="json") for clause in brief.clauses],
        author=author,
        note=note,
        created_at=at,
    )


def _limits_set_by(job: JobRow, clause: ClauseRow) -> list[str]:
    return [limit["field"] for limit in job.brief_limits if limit.get("clause_id") == clause.id]


def _wording(edit: ClauseEdit) -> str | None:
    if edit.text is None:
        return None
    text = " ".join(edit.text.split())
    if not text:
        raise Invalid("A line needs words. Withdraw it if it should no longer apply.")
    return text


def _origin(job: JobRow) -> ClauseOrigin:
    return ClauseOrigin.STATED if job.phase in _BEFORE_WORK else ClauseOrigin.AMENDED


def _change(job: JobRow, clause: ClauseRow, edit: ClauseEdit, text: str | None) -> list[str]:
    """Apply the edit and name what it did. Empty when everything already was that way."""
    changes = []
    if text is not None and text != clause.text:
        clause.text, clause.origin = text, _origin(job)
        changes.append("reworded")
    elif edit.confirm and clause.origin == ClauseOrigin.ASSUMED:
        clause.origin = ClauseOrigin.CONFIRMED
        changes.append("confirmed")
    if edit.required is not None and edit.required != clause.required:
        clause.required = edit.required
        changes.append("made required" if edit.required else "made optional")
    if edit.active is not None and edit.active != clause.active:
        clause.active = edit.active
        changes.append("restored" if edit.active else "withdrawn")
    return changes


def _note(clause: ClauseRow, changes: list[str]) -> str:
    return f"Line {clause.number} {' and '.join(changes)}."


async def _still_blocked(session: AsyncSession, job_id: str) -> bool:
    open_question = exists().where(
        QuestionRow.job_id == job_id, QuestionRow.blocking, QuestionRow.answer.is_(None)
    )
    return bool(await session.scalar(select(open_question)))
