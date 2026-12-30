"""Proposing lessons from finished jobs.

A model reads the record and proposes; code decides whether the proposal may be stored, and a
person whether it is ever used. A proposal is kept only when the words it cites are in the record,
because models also "learn" from failures that never happened.
"""

import logging
from datetime import timedelta

from rapidfuzz import fuzz, utils
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    MemoryKind,
    MemoryStatus,
    SpendPurpose,
)
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.gateway.client import ModelClient
from dobby.gateway.types import ModelCall
from dobby.organisation.preferences import Preferences
from dobby.prompts import schemas
from dobby.prompts.registry import Prompts
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import JobRow, MemoryRow, VerdictRow

from .guard import concerns_rules, private_detail
from .memories import Memories
from .recall import Recall
from .record import JobRecord, add_edits, read_record

logger = logging.getLogger(__name__)

_RECENT = timedelta(days=7)  # so that turning learning on does not work through all of history
_ALIKE = 85  # of 100: the same lesson in slightly other words
_SHOWN = 60  # known lessons, the newest; code compares with all of them
_LEAST_EVIDENCE = 12  # characters; "the" is in every record


class Lessons:
    def __init__(
        self,
        database: Database,
        blobs: Blobs,
        clock: Clock,
        preferences: Preferences,
        prompts: Prompts,
        models: ModelClient,
        memories: Memories,
        recall: Recall,
    ) -> None:
        self._database = database
        self._blobs = blobs
        self._clock = clock
        self._preferences = preferences
        self._prompts = prompts
        self._models = models
        self._memories = memories
        self._recall = recall

    async def run_due(self, most: int = 3) -> int:
        """Look at jobs that finished or got a verdict since the last time. For the worker."""
        count = 0
        while count < most and (job_id := await self._claim()):
            count += 1
            try:
                await self._prompts.refresh()  # another process may have put a version in use
                await self.learn_from(job_id)
            except DobbyError as problem:
                # Learning is optional. The job was claimed, so a failure is not repeated for ever.
                logger.warning("Nothing was learned from %s: %s", job_id, problem)
        return count

    async def learn_from(self, job_id: str) -> list[str]:
        """Propose lessons from one job, and return the ids of the new candidates."""
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None:
                return []
            await self._recall.settle(session, job)
            record, edits = await read_record(session, job)
            known = await self._known(session, job)
        if not (await self._preferences.get()).learn_from_jobs:
            return []
        await add_edits(record, job.requested_by, self._blobs, edits)
        if not record.events:
            return []
        proposals, prompt = await self._ask(job, record, known)
        stored = []
        for lesson in proposals:
            if lesson.kind != "method" and job.requested_by_id is None:
                continue  # nobody is left whose preference it could be
            if problem := objection(lesson, record, [row.text for row in known]):
                logger.info("A lesson from %s was not kept: %s", job_id, problem)
                continue
            row = self._candidate(job, lesson, prompt)
            async with self._database.session() as session:
                await self._memories.propose(session, row)
            known.append(row)
            stored.append(row.id)
        return stored

    async def _claim(self) -> str | None:
        now = self._clock.now()
        judged_since = (
            select(VerdictRow.id)
            .where(VerdictRow.job_id == JobRow.id, VerdictRow.at > JobRow.learned_at)
            .exists()
        )
        due = (
            select(JobRow.id)
            .where(
                JobRow.status.in_(FINAL_STATUSES),
                or_(
                    JobRow.learned_at.is_(None) & (JobRow.finished_at > now - _RECENT),
                    JobRow.learned_at < JobRow.finished_at,
                    judged_since,
                ),
            )
            .order_by(JobRow.finished_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        async with self._database.session() as session:
            return await session.scalar(
                update(JobRow)
                .where(JobRow.id == due.scalar_subquery())
                .values(learned_at=now)
                .returning(JobRow.id)
            )

    async def _known(self, session: AsyncSession, job: JobRow) -> list[MemoryRow]:
        own = MemoryRow.person_id.is_(None) | (MemoryRow.person_id == job.requested_by_id)
        # Retired ones too, so that a rejected lesson is not proposed again.
        query = select(MemoryRow).where(own).order_by(MemoryRow.id.desc())
        return list((await session.scalars(query)).all())

    async def _ask(
        self, job: JobRow, record: JobRecord, known: list[MemoryRow]
    ) -> tuple[list[schemas.Lesson], str]:
        shown = [row.text for row in known if row.kind != MemoryKind.PERSONAL][:_SHOWN]
        prompt = self._prompts.render(
            "learn",
            model=job.model,
            request=job.request,
            outcome=record.outcome,
            record=record.text,
            known="\n".join(f"- {text}" for text in shown),
        )
        call = ModelCall(
            model_ref=job.model,  # the one that was allowed to see this material
            system=prompt.text,
            messages=prompt.messages(),
            purpose=SpendPurpose.LEARNING,
            max_output=2_000,
        )
        answer = await self._models.structured(call, schemas.Lessons)
        return answer.lessons[:2], f"{prompt.name}@{prompt.version}"

    def _candidate(self, job: JobRow, lesson: schemas.Lesson, prompt: str) -> MemoryRow:
        now = self._clock.now()
        kind = MemoryKind(lesson.kind)
        return MemoryRow(
            kind=kind,
            status=MemoryStatus.CANDIDATE,
            text=lesson.text,
            applies_to=lesson.applies_to,
            origin="job",
            person_id=None if kind == MemoryKind.METHOD else job.requested_by_id,
            job_id=job.id,
            proposed_by=prompt,
            evidence=lesson.evidence,
            created_at=now,
            updated_at=now,
        )


def objection(lesson: schemas.Lesson, record: JobRecord, known: list[str]) -> str | None:
    """Why this proposal is not stored, or None."""
    if not lesson.text or len(lesson.text.split()) > 60:
        return "it is empty or too long to be one instruction"
    if topic := concerns_rules(f"{lesson.applies_to}. {lesson.text}"):
        return f"it is about {topic}, which lessons may not touch"
    evidence = _plain(lesson.evidence)
    if len(evidence) < _LEAST_EVIDENCE or evidence not in _plain(record.text):
        return "the event it cites is not in the record"
    if lesson.kind != "method" and not any(
        evidence in _plain(event) for event in record.events if event not in record.by_others
    ):
        return "it comes from somebody other than the person it would be about"
    if lesson.kind == "method":
        if not lesson.applies_to:
            return "it does not say when it applies"
        if detail := private_detail(f"{lesson.text}\n{lesson.applies_to}", record.text):
            return f'it mentions "{detail}", which belongs to that job'
    alike = (
        fuzz.token_sort_ratio(lesson.text, text, processor=utils.default_process) for text in known
    )
    if any(ratio >= _ALIKE for ratio in alike):
        return "it is already known"
    return None


def _plain(text: str) -> str:
    return " ".join(text.casefold().split()).strip(' ."…')
