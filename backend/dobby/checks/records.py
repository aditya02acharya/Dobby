"""Everything a decision about a job rests on, read in one transaction.

The plan, the staleness of a result and the outcome are all computed from this snapshot. None of
them can therefore depend on what an agent says, or on somebody remembering to call something.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.policy import limits_of
from dobby.contract import (
    ActionStatus,
    CheckStatus,
    CommandKind,
    CommandStatus,
    DeliverableKind,
    EffectiveLimits,
    JobMode,
    JobStatus,
    Settings,
    SpendPurpose,
)
from dobby.core.errors import NotFound
from dobby.evidence.records import ClaimRecord, claims_behind
from dobby.store.tables import (
    ActionRow,
    Base,
    BriefRow,
    CheckRow,
    ClaimRow,
    ClauseRow,
    CommandRow,
    ConflictRow,
    DeliverableRow,
    DeliverableVersionRow,
    EventRow,
    EvidenceRow,
    FactRow,
    FileRow,
    JobFileRow,
    JobRow,
    LockedPassageRow,
    PersonRow,
    QuestionRow,
    SourceRow,
    SpendEntryRow,
    StandingWorkRow,
)

from .nature import WITHOUT_WORDS, kinds_of
from .reading import opened_files

_INSTRUCTIONS = (CommandKind.STEER, CommandKind.REVISE)
_WORK = (SpendPurpose.WORK, SpendPurpose.DELEGATED)


@dataclass(frozen=True)
class Spending:
    calls_without_cost: int
    unsettled_calls: int
    unsettled_usd: Decimal


@dataclass(frozen=True)
class JobRecords:
    job: JobRow
    brief: BriefRow | None  # the newest version
    limits: EffectiveLimits
    clauses: Sequence[ClauseRow]
    questions: Sequence[QuestionRow]
    instructions: Sequence[CommandRow]  # what a person said after the request
    deliverables: Sequence[DeliverableRow]
    versions: dict[str, DeliverableVersionRow]  # the current one of each deliverable
    locks: Sequence[LockedPassageRow]
    facts: Sequence[FactRow]
    claims: Sequence[ClaimRow]
    evidence: dict[str, Sequence[EvidenceRow]]  # by claim
    sources: Sequence[SourceRow]
    conflicts: Sequence[ConflictRow]
    actions: Sequence[ActionRow]
    files: Sequence[FileRow]  # supplied with the request
    opened: frozenset[str]  # ids of those that were read
    standing: StandingWorkRow | None
    told: Sequence[str]  # names of those who hear about the results of standing work
    spending: Spending
    checks: Sequence[CheckRow]
    failed_versions: dict[str, int]  # by deliverable: the first that failed since it was complete
    ended_at: datetime | None  # when the gate first decided this round
    worked_by: frozenset[str]  # models that did the work

    @property
    def active_clauses(self) -> list[ClauseRow]:
        return [clause for clause in self.clauses if clause.active]

    @property
    def waiting_instructions(self) -> list[CommandRow]:
        """Said by a person and not yet taken into account."""
        return [each for each in self.instructions if each.status == CommandStatus.RECEIVED]

    @property
    def abandoned_actions(self) -> list[ActionRow]:
        """Those that ended without anybody deciding on them, and that nothing replaced."""
        return self._left_undone({ActionStatus.VOIDED, ActionStatus.EXPIRED})

    @property
    def refused_actions(self) -> list[ActionRow]:
        """Those that a person or the limits said no to, and that nothing replaced."""
        return self._left_undone({ActionStatus.DENIED})

    def _left_undone(self, statuses: Collection[ActionStatus]) -> list[ActionRow]:
        replaced = {each.replaces_id for each in self.actions}
        done = {
            (each.tool, each.destination, each.title)
            for each in self.actions
            if each.status == ActionStatus.CONFIRMED
        }
        return [
            each
            for each in self.actions
            if each.status in statuses
            and each.id not in replaced
            and (each.tool, each.destination, each.title) not in done
        ]

    def cut_short(self, action: ActionRow) -> bool:
        """Whether an abandoned action was still open when this round of work ended."""
        closed, ended = action.finished_at, self.ended_at
        return closed is not None and ended is not None and closed >= ended

    @property
    def is_direct(self) -> bool:
        return self.job.mode == JobMode.DIRECT

    def version(self, deliverable: DeliverableRow) -> DeliverableVersionRow | None:
        return self.versions.get(deliverable.id)

    def deliverables_of(self, clause: ClauseRow) -> list[DeliverableRow]:
        """Those the clause names, or all of them when it names none that exists."""
        named = [each for each in self.deliverables if each.id in clause.deliverable_ids]
        return named or list(self.deliverables)

    def claims_in(self, deliverable: DeliverableRow) -> list[ClaimRow]:
        """With the claims that they follow from."""
        used = {claim.number for claim in self.claims if deliverable.id in claim.deliverable_ids}
        used |= claims_behind([ClaimRecord(claim, []) for claim in self.claims], used)
        return [claim for claim in self.claims if claim.number in used]

    def evidence_of(self, claims: Iterable[ClaimRow]) -> list[EvidenceRow]:
        return [row for claim in claims for row in self.evidence.get(claim.id, ())]

    def source(self, source_id: str) -> SourceRow | None:
        return next((source for source in self.sources if source.id == source_id), None)


@dataclass(frozen=True)
class Subject:
    """What one check is about: a deliverable, a clause, or the job when both are None."""

    records: JobRecords
    deliverable: DeliverableRow | None = None
    clause: ClauseRow | None = None

    @property
    def deliverables(self) -> list[DeliverableRow]:
        if self.deliverable is not None:
            return [self.deliverable]
        if self.clause is not None:
            return self.records.deliverables_of(self.clause)
        return list(self.records.deliverables)

    @property
    def kinds(self) -> frozenset[DeliverableKind]:
        """What the deliverable is, whatever the agent called it."""
        if self.deliverable is None:
            return frozenset()
        return kinds_of(self.deliverable.kind, self.deliverable.filename)

    @property
    def has_words(self) -> bool:
        """Whether it is meant to be read, unlike a program or a drawing."""
        return bool(self.kinds - WITHOUT_WORDS)

    @property
    def versions(self) -> dict[str, int]:
        """The version of each deliverable looked at."""
        return {each.id: each.current_version for each in self.deliverables}

    @property
    def version(self) -> int | None:
        """The version looked at, when that is one deliverable."""
        if len(self.deliverables) != 1:
            return None
        return self.deliverables[0].current_version or None


async def load(
    session: AsyncSession, settings: Settings, job_id: str, *, lock: bool = False
) -> JobRecords:
    """`lock` keeps every other writer of this job waiting until the transaction ends."""
    # `key_share` lets others add rows that refer to the job, such as events, meanwhile.
    held = {"key_share": True} if lock else None
    job = await session.get(JobRow, job_id, with_for_update=held)
    if job is None:
        raise NotFound("There is no such job.")

    async def all_of[Row: Base](table: type[Row], *order: object) -> Sequence[Row]:
        query = select(table).where(table.job_id == job_id).order_by(*order)  # ty: ignore
        return (await session.scalars(query)).all()

    clauses = await all_of(ClauseRow, ClauseRow.number)
    claims = await all_of(ClaimRow, ClaimRow.number)
    evidence: dict[str, list[EvidenceRow]] = {claim.id: [] for claim in claims}
    passages = (
        select(EvidenceRow).where(EvidenceRow.claim_id.in_(evidence)).order_by(EvidenceRow.id)
    )
    for row in await session.scalars(passages):
        evidence[row.claim_id].append(row)

    deliverables = await all_of(DeliverableRow, DeliverableRow.created_at, DeliverableRow.id)
    ids = [each.id for each in deliverables]
    current = (
        select(DeliverableVersionRow)
        .join(DeliverableRow, DeliverableRow.id == DeliverableVersionRow.deliverable_id)
        .where(
            DeliverableRow.job_id == job_id,
            DeliverableVersionRow.number == DeliverableRow.current_version,
        )
    )
    locks = (
        select(LockedPassageRow)
        .where(LockedPassageRow.deliverable_id.in_(ids))
        .order_by(LockedPassageRow.id)
    )
    supplied = (
        select(FileRow)
        .join(JobFileRow, JobFileRow.file_id == FileRow.id)
        .where(JobFileRow.job_id == job_id)
        .order_by(FileRow.id)
    )
    said = (
        select(CommandRow)
        .where(CommandRow.job_id == job_id, CommandRow.kind.in_(_INSTRUCTIONS))
        .where(CommandRow.status != CommandStatus.SUPERSEDED)
        .order_by(CommandRow.at, CommandRow.id)
    )
    newest_brief = (
        select(BriefRow).where(BriefRow.job_id == job_id).order_by(BriefRow.version.desc()).limit(1)
    )
    sources = await all_of(SourceRow, SourceRow.number)
    files = (await session.scalars(supplied)).all()
    standing = await session.get(StandingWorkRow, job.standing_id) if job.standing_id else None
    return JobRecords(
        job=job,
        brief=await session.scalar(newest_brief),
        limits=limits_of(job, settings, {each.id for each in clauses if not each.active}),
        clauses=clauses,
        questions=await all_of(QuestionRow, QuestionRow.asked_at, QuestionRow.id),
        instructions=(await session.scalars(said)).all(),
        deliverables=deliverables,
        versions={row.deliverable_id: row for row in await session.scalars(current)},
        locks=(await session.scalars(locks)).all(),
        facts=await all_of(FactRow, FactRow.key),
        claims=claims,
        evidence={claim_id: tuple(rows) for claim_id, rows in evidence.items()},
        sources=sources,
        conflicts=await all_of(ConflictRow, ConflictRow.created_at, ConflictRow.id),
        actions=await all_of(ActionRow, ActionRow.proposed_at, ActionRow.id),
        files=files,
        opened=await opened_files(session, job_id, files, sources),
        standing=standing,
        told=await _told(session, standing) if standing else (),
        spending=await _spending(session, job_id),
        checks=await all_of(CheckRow, CheckRow.created_at, CheckRow.id),
        failed_versions=await _failed_versions(session, job_id),
        ended_at=await _ended_at(session, job),
        worked_by=await _worked_by(session, job),
    )


async def _told(session: AsyncSession, standing: StandingWorkRow) -> Sequence[str]:
    """Without anybody named, whoever set it up is told (`standing.reports`)."""
    names = select(PersonRow.name).order_by(PersonRow.name)
    named = await session.scalars(names.where(PersonRow.id.in_(standing.recipients)))
    creator = names.where(PersonRow.id == standing.created_by_id)
    return named.all() or (await session.scalars(creator)).all()


async def _spending(session: AsyncSession, job_id: str) -> Spending:
    unsettled = SpendEntryRow.settled.is_(False)
    without_cost = SpendEntryRow.settled & SpendEntryRow.actual_usd.is_(None)
    query = select(
        func.count().filter(without_cost),
        func.count().filter(unsettled),
        func.coalesce(func.sum(SpendEntryRow.reserved_usd).filter(unsettled), Decimal(0)),
    ).where(SpendEntryRow.job_id == job_id, or_(unsettled, without_cost))
    unknown, open_calls, held = (await session.execute(query)).one()
    return Spending(unknown, open_calls, held)


async def _failed_versions(session: AsyncSession, job_id: str) -> dict[str, int]:
    """Since it was last complete: what is sent back in another round is still being repaired."""
    of_job = EventRow.job_id == job_id
    complete = select(func.max(EventRow.seq)).where(
        of_job, EventRow.type == "outcome", EventRow.data["status"].astext == JobStatus.COMPLETE
    )
    query = select(EventRow.data["versions"]).where(
        of_job,
        EventRow.type == "check.finished",
        EventRow.data["status"].astext == CheckStatus.FAILED,
        EventRow.seq > func.coalesce(complete.scalar_subquery(), 0),
    )
    first: dict[str, int] = {}
    for versions in await session.scalars(query):
        for deliverable_id, version in (versions or {}).items():
            if version:
                first[deliverable_id] = min(version, first.get(deliverable_id, version))
    return first


async def _ended_at(session: AsyncSession, job: JobRow) -> datetime | None:
    """Not `finished_at`, which is empty again as soon as somebody asks for another check."""
    return await session.scalar(
        select(func.min(EventRow.at)).where(
            EventRow.job_id == job.id,
            EventRow.type == "outcome",
            EventRow.data["round"].astext == str(job.round),
        )
    )


async def _worked_by(session: AsyncSession, job: JobRow) -> frozenset[str]:
    """Also those from before a change of model."""
    used = await session.scalars(
        select(SpendEntryRow.model)
        .where(SpendEntryRow.job_id == job.id, SpendEntryRow.purpose.in_(_WORK))
        .distinct()
    )
    return frozenset([job.model, *used])
