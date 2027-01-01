"""Everything about one job, put together from the services that own each part."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.ledger import Actions
from dobby.actions.policy import Policy
from dobby.budget.ledger import Budget
from dobby.checks import Checks
from dobby.choices.reading import ChoiceReader
from dobby.contract import (
    Away,
    Decision,
    Digest,
    EffectiveLimits,
    JobCard,
    JobDetail,
    JobStatus,
    Milestone,
    Outcome,
    Person,
    Question,
    Source,
    Stall,
    Strand,
    StrandRole,
    Suggestion,
    TimeSummary,
    Verdict,
)
from dobby.core.clock import Clock
from dobby.core.errors import NotFound
from dobby.deliverables.facts import Facts
from dobby.deliverables.service import Deliverables
from dobby.evidence.claims import Evidences
from dobby.evidence.conflicts import Conflicts
from dobby.learning.using import used_in
from dobby.organisation.access import (
    Authority,
    may,
    may_change,
    names_of,
    taken_out,
    without_hidden_jobs,
)
from dobby.organisation.preferences import Preferences
from dobby.sources.materials import Materials
from dobby.store.job_state import elapsed, is_final, worked_in_round
from dobby.store.session import Database
from dobby.store.tables import (
    AskAnswerRow,
    ClaimRow,
    DecisionRow,
    JobGrantRow,
    JobRow,
    MilestoneRow,
    OutcomeRow,
    PersonRow,
    QuestionRow,
    SourceRow,
    SpendEntryRow,
    StrandRow,
    SuggestionRow,
    TriggerDeliveryRow,
    VerdictRow,
)

from .agreement import read_brief
from .asked import for_reader, with_answers
from .cards import cards
from .command_view import commands_of
from .guesses import guesses_of
from .history import RoundHistory
from .last_results import with_last_results


class OutcomePreview(Protocol):
    """`checks.Gate`, as far as reading a job needs it."""

    async def preview(self, job_id: str) -> Outcome: ...

    async def read_digest(self, job_id: str) -> Digest: ...


class ShareOfSaid(Protocol):
    """`engine.SaidShare`: how much of what the model reads at once people's words take."""

    async def of_job(
        self, session: AsyncSession, job: JobRow, limits: EffectiveLimits
    ) -> float: ...


class JobReader:
    def __init__(
        self,
        database: Database,
        clock: Clock,
        preferences: Preferences,
        policy: Policy,
        budget: Budget,
        gate: OutcomePreview,
        checks: Checks,
        actions: Actions,
        evidences: Evidences,
        conflicts: Conflicts,
        deliverables: Deliverables,
        facts: Facts,
        materials: Materials,
        rounds: RoundHistory,
        choices: ChoiceReader,
        said: ShareOfSaid,
    ) -> None:
        self._database = database
        self._clock = clock
        self._preferences = preferences
        self._policy = policy
        self._budget = budget
        self._gate = gate
        self._checks = checks
        self._actions = actions
        self._evidences = evidences
        self._conflicts = conflicts
        self._deliverables = deliverables
        self._facts = facts
        self._materials = materials
        self._rounds = rounds
        self._choices = choices
        self._said = said

    async def card(self, job_id: str) -> JobCard:
        settings = await self._preferences.get()
        async with self._database.session() as session:
            [card] = await cards(session, [await _job(session, job_id)], settings)
            return card

    async def detail(self, job_id: str, reader: Person | None = None) -> JobDetail:
        """The caller has checked that the reader may see the job. They are told who can answer in
        it if they cannot."""
        settings = await self._preferences.get()
        limits = await self._policy.effective(job_id)
        async with self._database.session() as session:
            job = await _job(session, job_id)
            [card] = await cards(session, [job], settings)
            card.request = job.request
            final = is_final(job)
            outcome = await _outcome(session, job) if final else None
            own = {
                "news": await _news(session, job),
                "brief": await read_brief(session, job_id),
                "questions": await _questions(session, job_id),
                "said_share": await self._said.of_job(session, job, limits),
                "guesses": await guesses_of(session, job_id),
                "sources": await _sources(session, job_id),
                "milestones": await _milestones(session, job_id),
                "decisions": await _decisions(session, job_id),
                "strands": await _strands(session, job),
                "commands": await commands_of(session, job_id),
                "outcome": Outcome.model_validate(outcome) if outcome else None,
                "verdict": await _verdict(session, outcome) if outcome else None,
                "kept_used": await used_in(session, job_id),
                "suggestion": await _suggestion(session, job_id, reader) if reader else None,
                "stall": Stall.model_validate(job.stall) if job.stall and not final else None,
                "away": _away(job),
            }
            if reader is not None and not may_change(reader, job):
                own["may_answer"] = await names_of(session, job, Authority.CHANGE)
            viewers, approvers = await _grants(session, job_id)
            answers = await _answers(session, job)
        if outcome and own["outcome"]:
            own["outcome"].digest = await self._digest(job, outcome, answers, reader)
        checks = await self._checks.list(job_id)
        async with self._database.session() as session:
            checks = await with_last_results(session, job_id, checks)
        materials = await self._materials.of_job(job_id)
        if reader is not None:
            async with self._database.session() as session:
                gone = await taken_out(session, reader, job_id)
                materials = await without_hidden_jobs(session, reader, materials)
            own["sources"] = [each for each in own["sources"] if each.file_id not in gone]
        return JobDetail(
            **dict(card),
            **own,
            limits=limits,
            time=_time(job, limits, self._clock.now()),
            spend=await self._budget.summary(job_id),
            checks=checks,
            actions=await self._actions.of_job(job_id),
            claims=await self._evidences.of_job(job_id),
            conflicts=await self._conflicts.of_job(job_id),
            deliverables=await self._deliverables.of_job(job_id),
            facts=await self._facts.of_job(job_id),
            choices=await self._choices.of_job(job_id),
            files=list(materials),
            materials=materials,
            if_stopped_now=None if final else await self._gate.preview(job_id),
            review_model=job.review_model or settings.review_model or job.model,
            prompt_versions=job.prompt_versions,
            viewers=viewers,
            approvers=approvers,
            rounds=await self._rounds.of_job(job_id),
        )

    async def _digest(
        self,
        job: JobRow,
        outcome: OutcomeRow,
        answers: Sequence[AskAnswerRow],
        reader: Person | None,
    ) -> Digest:
        """That of a job which ended before there were any is made from what is stored about it."""
        has_one = outcome.digest_basis or job.status == JobStatus.CANCELLED
        stored = Digest.model_validate(outcome.digest)
        digest = with_answers(stored if has_one else await self._gate.read_digest(job.id), answers)
        if reader is None:
            return digest
        needs = await self._checks.closable(job.id)
        async with self._database.session() as session:
            who_may = {
                each: await names_of(session, job, each)
                for each in {Authority.CHANGE, *needs.values()}
                if not await may(session, reader, job, each)
            }
        return for_reader(digest, needs, who_may)


async def _news(session: AsyncSession, job: JobRow) -> str | None:
    if job.standing_id is None:
        return None
    of_job = TriggerDeliveryRow.job_id == job.id
    return await session.scalar(select(TriggerDeliveryRow.news).where(of_job).limit(1))


async def _answers(session: AsyncSession, job: JobRow) -> list[AskAnswerRow]:
    """To what the present round asked."""
    of_round = (AskAnswerRow.job_id == job.id, AskAnswerRow.round == job.round)
    return list(await session.scalars(select(AskAnswerRow).where(*of_round)))


async def _job(session: AsyncSession, job_id: str) -> JobRow:
    job = await session.get(JobRow, job_id)
    if job is None:
        raise NotFound("There is no such job, or you may not see it.")
    return job


def _time(job: JobRow, limits: EffectiveLimits, at: datetime) -> TimeSummary:
    working, waiting = elapsed(job, at)
    minutes = limits.working_minutes
    return TimeSummary(
        working_seconds=round(working),
        waiting_seconds=round(waiting),
        round_working_seconds=round(worked_in_round(job, at)),
        working_limit_seconds=None if minutes is None else minutes * 60,
        deadline_at=limits.deadline_at,
        unlikely_to_fit=None if is_final(job) else job.unlikely_to_fit,
    )


def _away(job: JobRow) -> Away | None:
    if job.status != JobStatus.QUEUED or job.trouble_since is None or job.wake_at is None:
        return None
    # A fault of our own leaves the name of an earlier outage where it was.
    only_away = job.outages and not job.failures
    return Away.model_validate(
        {
            "with": job.trouble_with if only_away else "",
            "since": job.trouble_since,
            "tries_again_at": job.wake_at,
        }
    )


async def _outcome(session: AsyncSession, job: JobRow) -> OutcomeRow | None:
    return await session.scalar(
        select(OutcomeRow)
        .where(OutcomeRow.job_id == job.id, OutcomeRow.round == job.round)
        .order_by(OutcomeRow.decided_at.desc(), OutcomeRow.id.desc())
        .limit(1)
    )


async def _verdict(session: AsyncSession, outcome: OutcomeRow) -> Verdict | None:
    """A judgement of an earlier round says nothing about this result."""
    row = await session.scalar(select(VerdictRow).where(VerdictRow.outcome_id == outcome.id))
    return Verdict.model_validate(row) if row else None


async def _questions(session: AsyncSession, job_id: str) -> list[Question]:
    """Without those that a later one replaced. They stay in the record."""
    query = select(QuestionRow).where(
        QuestionRow.job_id == job_id, QuestionRow.replaced_by.is_(None)
    )
    rows = await session.scalars(query.order_by(QuestionRow.number))
    return [Question.model_validate(row) for row in rows]


async def _sources(session: AsyncSession, job_id: str) -> list[Source]:
    query = select(SourceRow).where(SourceRow.job_id == job_id).order_by(SourceRow.number)
    return [Source.model_validate(row) for row in await session.scalars(query)]


async def _milestones(session: AsyncSession, job_id: str) -> list[Milestone]:
    query = select(MilestoneRow).where(MilestoneRow.job_id == job_id)
    rows = await session.scalars(query.order_by(MilestoneRow.at, MilestoneRow.id))
    return [Milestone.model_validate(row) for row in rows]


async def _decisions(session: AsyncSession, job_id: str) -> list[Decision]:
    query = select(DecisionRow).where(DecisionRow.job_id == job_id)
    rows = await session.scalars(query.order_by(DecisionRow.at, DecisionRow.id))
    return [Decision.model_validate(row) for row in rows]


async def _strands(session: AsyncSession, job: JobRow) -> list[Strand]:
    spending = await session.execute(
        select(SpendEntryRow.strand_id, func.sum(SpendEntryRow.actual_usd))
        .where(SpendEntryRow.job_id == job.id, SpendEntryRow.strand_id.is_not(None))
        .group_by(SpendEntryRow.strand_id)
    )
    spent = dict(spending.all())
    claims: dict[str, list[int]] = defaultdict(list)
    found = select(ClaimRow.strand_id, ClaimRow.number).where(ClaimRow.job_id == job.id)
    for strand_id, number in await session.execute(found.order_by(ClaimRow.number)):
        if strand_id:
            claims[strand_id].append(number)
    query = select(StrandRow).where(StrandRow.job_id == job.id)
    return [
        Strand(
            id=row.id,
            role=row.role,
            title=row.title,
            assignment=row.assignment,
            model=row.model,
            status=row.status,
            steps=job.step if row.role == StrandRole.LEAD else row.steps,
            spent_usd=spent.get(row.id) or Decimal(0),
            activity=row.activity,
            result=row.result,
            round=row.round,
            lines=row.lines,
            sources=row.sources,
            facts=row.facts,
            claims=claims[row.id],
        )
        for row in await session.scalars(query.order_by(StrandRow.created_at, StrandRow.id))
    ]


async def _suggestion(session: AsyncSession, job_id: str, reader: Person) -> Suggestion | None:
    """Only for the person who is to say yes or no, and only until they have."""
    found = await session.execute(
        select(SuggestionRow, JobRow.title)
        .outerjoin(JobRow, JobRow.id == SuggestionRow.earlier_job_id)
        .where(
            SuggestionRow.job_id == job_id,
            SuggestionRow.person_id == reader.id,
            SuggestionRow.refused.is_(False),
        )
    )
    if (first := found.first()) is None:
        return None
    row, title = first
    return Suggestion(
        text=row.text,
        words=row.words,
        earlier_job_id=row.earlier_job_id,
        earlier_title=title or "",
    )


async def _grants(session: AsyncSession, job_id: str) -> tuple[list[str], list[str]]:
    """Names of those who may view the job, and of those who may also approve its actions."""
    query = (
        select(PersonRow.name, JobGrantRow.can_approve)
        .join(PersonRow, PersonRow.id == JobGrantRow.person_id)
        .where(JobGrantRow.job_id == job_id)
        .order_by(PersonRow.name)
    )
    rows = (await session.execute(query)).all()
    return (
        [name for name, can_approve in rows if not can_approve],
        [name for name, can_approve in rows if can_approve],
    )
