"""Suggesting something to keep, from what happened in a finished job.

A model reads the record and proposes; code decides whether the proposal may be shown, and the
person who asked for the job whether it is kept. What happened once is no habit. So either that
person said in so many words that it holds for later work, or the same happened in two jobs.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from rapidfuzz import fuzz, utils
from sqlalchemy import or_, select, update

from dobby.contract import (
    FINAL_STATUSES,
    LONGEST_KEPT,
    KeptAbout,
    KeptWrite,
    Person,
    SpendPurpose,
)
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError, NotFound
from dobby.core.secrets import find_secrets
from dobby.gateway.client import ModelClient
from dobby.gateway.types import ModelCall
from dobby.organisation.access import require_job
from dobby.organisation.preferences import Preferences
from dobby.prompts.registry import Prompts
from dobby.prompts.schemas import Suggestion, Suggestions
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, KeptRow, SuggestionRow, VerdictRow

from .kept import KeptSentences, plain_sentence
from .own_words import own_words
from .private import private_detail
from .record import Happening, JobRecord, read_record

logger = logging.getLogger(__name__)

_RECENT = timedelta(days=7)  # so that turning this on does not work through all of history
_LONGEST_REQUEST = 4_000  # characters: what the job was about, and not all that came with it
_LOOK_BACK = timedelta(days=180)
_EARLIER = 8  # jobs of the same person that are compared
_LONGEST_EARLIER = 1_500  # characters of each
_ALIKE = 85  # of 100: the same sentence in slightly other words
_LEAST_EVIDENCE = 12  # characters; "the" is in every record


@dataclass(frozen=True)
class Earlier:
    """An earlier job of the same person, as the model is shown it."""

    job_id: str
    title: str
    happenings: Sequence[Happening]

    @property
    def text(self) -> str:
        return "\n".join(each.text for each in self.happenings)[:_LONGEST_EARLIER]


class Suggesting:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        blobs: Blobs,
        clock: Clock,
        preferences: Preferences,
        prompts: Prompts,
        models: ModelClient,
        kept: KeptSentences,
    ) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock
        self._preferences = preferences
        self._prompts = prompts
        self._models = models
        self._kept = kept

    async def run_due(self, most: int = 3) -> int:
        """Look at jobs that finished or got a verdict since the last time. For the worker."""
        count = 0
        while count < most and (job_id := await self._claim()):
            count += 1
            try:
                await self._prompts.refresh()  # another process may have put a version in use
                await self.look_at(job_id)
            except DobbyError as problem:
                # This is optional. The job was claimed, so a failure is not repeated for ever.
                logger.warning("Nothing could be learned from %s: %s", job_id, problem)
        return count

    async def look_at(self, job_id: str) -> bool:
        """Suggest at most one thing. Whether something was suggested."""
        if not (await self._preferences.get()).learn_from_jobs:
            return False
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None or job.requested_by_id is None:
                return False  # nobody is left who could say yes
            asked = select(SuggestionRow.id).where(SuggestionRow.job_id == job_id)
            if await session.scalar(asked):
                return False
        record = await read_record(self._database, self._blobs, job)
        if not record.happenings:
            return False
        earlier = await self._earlier(job)
        if not earlier and not any(each.said for each in record.happenings):
            return False  # it happened once, and nobody said that it holds for more
        known = await self._known(job.requested_by_id)
        proposals, prompt = await self._ask(job, record, earlier, known)
        for proposal in proposals:
            if problem := objection(proposal, record, earlier, known):
                logger.info("A suggestion from %s was not shown: %s", job_id, problem)
                continue
            await self._show(job, job.requested_by_id, proposal, earlier, prompt)
            return True
        return False

    async def answer(self, job_id: str, person: Person, *, keep: bool) -> None:
        """A yes puts it in use for this person's jobs. A no is remembered."""
        async with self._database.session() as session:
            await require_job(session, person, job_id)
            row = await session.scalar(
                select(SuggestionRow)
                .where(
                    SuggestionRow.job_id == job_id,
                    SuggestionRow.person_id == person.id,
                    SuggestionRow.refused.is_(False),
                )
                .with_for_update()
            )
            if row is None:
                raise NotFound("This has been answered already.")
            if keep:
                write = KeptWrite(text=row.text, about=row.about, kinds=row.kinds, job_id=job_id)
                await self._kept.add(
                    session, write, person, evidence=row.words, suggested_by=row.made_by
                )
                await session.delete(row)
            else:
                row.refused = True
            await self._events.append(session, job_id, "kept.answered", {"keep": keep}, person.name)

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

    async def _earlier(self, job: JobRow) -> list[Earlier]:
        """What happened in other jobs of the same person. Only those of the same model, because
        it was allowed to see them."""
        query = (
            select(JobRow)
            .where(
                JobRow.id != job.id,
                JobRow.requested_by_id == job.requested_by_id,
                JobRow.model == job.model,
                JobRow.status.in_(FINAL_STATUSES),
                JobRow.finished_at > self._clock.now() - _LOOK_BACK,
            )
            .order_by(JobRow.finished_at.desc())
            .limit(_EARLIER)
        )
        async with self._database.session() as session:
            jobs = (await session.scalars(query)).all()
        found = []
        for each in jobs:
            record = await read_record(self._database, self._blobs, each)
            if record.happenings:
                found.append(Earlier(each.id, each.title, record.happenings))
        return found

    async def _known(self, person_id: str) -> list[str]:
        """What this person's jobs go by, and what they did not want to keep."""
        kept = or_(KeptRow.person_id.is_(None), KeptRow.person_id == person_id)
        async with self._database.session() as session:
            texts = await session.scalars(select(KeptRow.text).where(kept))
            refused = await session.scalars(
                select(SuggestionRow.text).where(SuggestionRow.person_id == person_id)
            )
            return [*texts, *refused]

    async def _ask(
        self, job: JobRow, record: JobRecord, earlier: Sequence[Earlier], known: Sequence[str]
    ) -> tuple[list[Suggestion], str]:
        prompt = self._prompts.render(
            "learn",
            model=job.model,
            request=job.request[:_LONGEST_REQUEST],
            outcome=record.outcome,
            record=record.text,
            earlier="\n\n".join(each.text for each in earlier),
            known="\n".join(f"- {text}" for text in known),
        )
        call = ModelCall(
            model_ref=job.model,  # the one that was allowed to see this material
            system=prompt.text,
            messages=prompt.messages(),
            prompts=(prompt,),
            purpose=SpendPurpose.LEARNING,
            max_output=2_000,
        )
        answer = await self._models.structured(call, Suggestions)
        return answer.suggestions, f"{prompt.name}@{prompt.version}"

    async def _show(
        self, job: JobRow, person_id: str, found: Suggestion, earlier: Sequence[Earlier], by: str
    ) -> None:
        before = _with_words(found.earlier, earlier)
        row = SuggestionRow(
            person_id=person_id,
            job_id=job.id,
            text=plain_sentence(found.text),
            about=KeptAbout(found.about),
            kinds=sorted(set(found.kinds)),
            words=found.evidence,
            earlier_job_id=before.job_id if before else None,
            made_by=by,
            at=self._clock.now(),
        )
        async with self._database.session() as session:
            session.add(row)
            await self._events.append(session, job.id, "kept.suggested", {})


def objection(
    found: Suggestion, record: JobRecord, earlier: Sequence[Earlier], known: Sequence[str]
) -> str | None:
    """Why this is not shown to anybody, or None."""
    if not 3 <= len(found.text.strip()) <= LONGEST_KEPT:
        return "it is empty or too long to be one sentence"
    if find_secrets(found.text):
        return "it has a secret in it"
    here = [each for each in record.happenings if _happened(found.evidence, each)]
    if not here:
        return "what it cites did not happen in the job"
    if found.about == KeptAbout.RESULT and not any(each.is_theirs for each in here):
        return "it is about what a person wants, and that person did not say it"
    before = _with_words(found.earlier, earlier)
    if before is None and found.earlier.strip():
        return "what it cites did not happen in an earlier job"
    if before is None and not any(_is_in(found.evidence, each.said) for each in here):
        return "it happened once, and nobody said that it holds for later work"
    if found.about == KeptAbout.METHOD:
        told = "\n".join([record.text, *(each.text for each in earlier)])
        if detail := private_detail(found.text, told):
            return f'it mentions "{detail}", which belongs to a job'
    alike = (
        fuzz.token_sort_ratio(found.text, text, processor=utils.default_process) for text in known
    )
    if any(ratio >= _ALIKE for ratio in alike):
        return "it is kept already, or was not wanted"
    return None


def _with_words(words: str, earlier: Sequence[Earlier]) -> Earlier | None:
    return next(
        (job for job in earlier if any(_happened(words, each) for each in job.happenings)), None
    )


def _happened(words: str, happening: Happening) -> bool:
    """A failed check quotes files and pages. Their words are no evidence, whatever they say."""
    if happening.is_theirs:
        return _is_in(words, happening.text)
    return _is_in(own_words(words), own_words(happening.text))


def _is_in(words: str, text: str) -> bool:
    return len(_plain(words)) >= _LEAST_EVIDENCE and _plain(words) in _plain(text)


def _plain(text: str) -> str:
    return " ".join(text.casefold().split()).strip(' ."…')
