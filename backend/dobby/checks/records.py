"""Everything a decision about a job rests on, read in one transaction.

The plan, the staleness of a result and the outcome are all computed from this snapshot. None of
them can therefore depend on what an agent says, or on somebody remembering to call something.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.policy import limits_of
from dobby.contract import (
    Act,
    ActionStatus,
    Ask,
    CommandKind,
    CommandStatus,
    DeliverableKind,
    EffectiveLimits,
    JobMode,
    RoundStatus,
    Settings,
)
from dobby.core.errors import NotFound
from dobby.deliverables.formats import is_page
from dobby.deliverables.locks import released_locks
from dobby.deliverables.looks.service import in_its_place
from dobby.deliverables.present import present
from dobby.evidence.records import ClaimRecord, claims_behind
from dobby.sources.coverage import Reading, readings
from dobby.sources.material_rows import Item, items_of
from dobby.sources.quotable import not_quotable
from dobby.sources.said import Typed, in_force, is_put_together, typed
from dobby.store.job_state import is_final
from dobby.store.tables import (
    ActionRow,
    AskAnswerRow,
    Base,
    BriefRow,
    CheckRow,
    ChoiceRow,
    ClaimRow,
    ClauseRow,
    CommandRow,
    ConflictRow,
    DeliverableRow,
    DeliverableVersionRow,
    EvidenceRow,
    FactRow,
    FileRow,
    JobRow,
    LockedPassageRow,
    OutcomeRow,
    QuestionRow,
    ReproductionRow,
    RoundRow,
    SourceRow,
    StandingWorkRow,
)

from . import history
from .nature import WITHOUT_WORDS, kinds_of
from .reading import opened_files

_RULES_FOR_ANY_PAGE = 3  # rules that know a page by its file
_INSTRUCTIONS = (CommandKind.STEER, CommandKind.REVISE)
_MAY_HAVE_HAPPENED = {ActionStatus.CONFIRMED, ActionStatus.UNKNOWN, ActionStatus.EXECUTING}


@dataclass(frozen=True)
class JobRecords:
    job: JobRow
    round: RoundRow | None
    went_back_to: RoundRow | None  # whose result stands again, instead of what came after it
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
    evidence: dict[str, Sequence[EvidenceRow]]  # by claim, without what may not be quoted
    sources: Sequence[SourceRow]
    conflicts: Sequence[ConflictRow]
    choices: Sequence[ChoiceRow]
    every_action: Sequence[ActionRow]
    material: Sequence[Item]  # what people handed over and did not take away or replace
    looks: Mapping[str, str]  # what a promised look is now, by the id of the file it was given in
    parts: Sequence[history.Part]  # of it, that an agent or a program had
    read: Mapping[str, Reading]  # how much of each item that makes, by its letter
    reproductions: Sequence[ReproductionRow]
    opened: frozenset[str]  # ids of the files that were read
    barred: Mapping[str, str]  # ids of the sources that support nothing, with the reason
    headline: str  # the result in a sentence of the lead, as it last handed it in
    report: str  # with which it handed in: the cause, open points, doubts about a check
    standing: StandingWorkRow | None
    told: Sequence[str]  # names of those who hear about the results of standing work
    unreported: Sequence[history.Unreported]
    spending: history.Spending
    checks: Sequence[CheckRow]
    found_before: Mapping[str, str]  # by check: with what it failed as the round before ended
    ask_answers: Sequence[AskAnswerRow]  # what somebody decided about a result, in any round
    failed_versions: dict[str, int]  # by deliverable: the first that failed since it was complete
    ended_at: datetime | None  # when the gate first decided this round
    pauses: Sequence[history.Pause]  # between the rounds that only went on with what was open
    worked_by: frozenset[str]  # models that did the work

    @property
    def weighed(self) -> frozenset[int]:
        """Numbers of the claims that stand for a choice. Code worked those out, from values that
        have claims of their own, so nobody has to judge or to find them."""
        return frozenset(each.claim_number for each in self.choices)

    @property
    def files(self) -> list[FileRow]:
        return sorted((item.file for item in self.material), key=lambda file: file.id)

    @property
    def opened_at(self) -> datetime:
        """When this round began."""
        return self.round.opened_at if self.round else self.job.created_at

    @property
    def active_clauses(self) -> list[ClauseRow]:
        return [clause for clause in self.clauses if clause.active]

    @property
    def typed(self) -> list[Typed]:
        """What people wrote themselves after the request. An instruction that Dobby put together
        quotes findings, and a finding must not become what clears it."""
        return typed(self.instructions, self.ask_answers)

    @property
    def own_instructions(self) -> list[CommandRow]:
        """As somebody typed them. What was decided about a result is told by the decisions."""
        said = in_force(self.instructions)
        return [each for each in said if each.text and not is_put_together(each)]

    def said_since(self, moment: datetime) -> list[CommandRow]:
        """Instructions that somebody gave later and has not taken back."""
        return [each for each in in_force(self.instructions) if each.text and each.at > moment]

    @property
    def waiting_instructions(self) -> list[CommandRow]:
        """Said by a person and not yet taken into account: no agent has answered with it."""
        return [each for each in self.instructions if each.seen_at_step is None]

    @property
    def waiting_answers(self) -> list[QuestionRow]:
        """The same for answers. A yes to the guess changes nothing, so nobody has to read it."""
        return [
            each
            for each in self.questions
            if each.answer and not each.agreed and not each.replaced_by
            if each.seen_at_step is None
        ]

    @property
    def settled(self) -> frozenset[str]:
        """What somebody closed in this round without a change of the work, as `Digest` names it."""
        return self._closed_by(each for each in self.ask_answers if each.round == self.job.round)

    @staticmethod
    def _closed_by(answers: Iterable[AskAnswerRow]) -> frozenset[str]:
        return frozenset(
            cover
            for asked, answer in ((Ask.model_validate(each.asked), each.answer) for each in answers)
            if answer is not None and asked.answers[answer].act == Act.SETTLE
            for cover in asked.covers
        )

    @property
    def abandoned_actions(self) -> list[ActionRow]:
        """Those that ended without anybody deciding on them, and that nothing replaced."""
        return self._left_undone({ActionStatus.VOIDED, ActionStatus.EXPIRED})

    @property
    def refused_actions(self) -> list[ActionRow]:
        """Those that a person or the limits said no to, and that nothing replaced."""
        return self._left_undone({ActionStatus.DENIED})

    @property
    def actions(self) -> list[ActionRow]:
        """What the result has to answer for. What a round wanted that was set aside is no part of
        it, unless it happened or may have."""
        behind = {each.id for each in self.done_behind}
        if self._is_set_aside:
            behind |= {
                each.id
                for each in self.every_action
                if each.status not in _MAY_HAVE_HAPPENED and self.is_left_behind(each.proposed_at)
            }
        return [each for each in self.every_action if each.id not in behind]

    @property
    def _is_set_aside(self) -> bool:
        """Whether this round was stopped, and the result of the one before it stands again."""
        return self.round is not None and self.round.status == RoundStatus.SET_ASIDE

    @property
    def done_behind(self) -> list[ActionRow]:
        """What happened in rounds that somebody went back behind. That cannot be taken back."""
        return [
            each
            for each in self.every_action
            if each.status == ActionStatus.CONFIRMED and self.is_left_behind(each.finished_at)
        ]

    def is_page(self, deliverable: DeliverableRow) -> bool:
        """What ended under older rules had to be promised as a page, and is judged by that. The
        changed copy of a page that the person gave may need the internet, as theirs did."""
        if deliverable.kind == DeliverableKind.INTERACTIVE:
            return True
        is_ours = self.job.rules_version >= _RULES_FOR_ANY_PAGE and not deliverable.base_file_id
        return is_ours and is_page(deliverable.kind, deliverable.filename)

    def is_left_behind(self, at: datetime | None) -> bool:
        """Whether something of that moment belongs to a round that somebody went back behind. It
        stays in the record, and takes nothing from what stands again."""
        then = self.went_back_to
        if at is None or then is None or then.closed_at is None or self.round is None:
            return False
        until = self.round.opened_at if self.round.from_round else self.round.closed_at
        return at > then.closed_at and (until is None or at <= until)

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
        """Whether an abandoned action was still open when the round ended that the result is of."""
        ended = self.pauses[0].start if self._is_set_aside and self.pauses else self.ended_at
        closed = action.finished_at
        return closed is not None and ended is not None and closed >= ended

    def is_still_open(self, action: ActionRow) -> bool:
        """Whether an abandoned action still has to be settled: it was cut short now, or earlier
        and the rounds since only went on from there. That a round has begun settles nothing."""
        if self.cut_short(action):
            return True
        closed = action.finished_at
        was_cut_short = closed and any(each.start <= closed <= each.end for each in self.pauses)
        is_settled = f"action:{action.id}" in self._closed_by(self.ask_answers)
        return bool(was_cut_short) and not is_settled

    @property
    def is_direct(self) -> bool:
        return self.job.mode == JobMode.DIRECT

    def version(self, deliverable: DeliverableRow) -> DeliverableVersionRow | None:
        return self.versions.get(deliverable.id)

    def told_above(self, deliverables: Iterable[DeliverableRow]) -> str:
        """What the lead said to a changed copy of a person's file, which is no place to say what
        was wrong with it. The person reads it above the work."""
        if not any(each.base_file_id for each in deliverables):
            return ""
        return "\n".join(filter(None, [self.headline, self.report]))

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
    def is_page(self) -> bool:
        """Whether it is one web page, to be used or looked at as it opens."""
        return self.deliverable is not None and self.records.is_page(self.deliverable)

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
    barred = await not_quotable(session, job_id)
    for row in await session.scalars(passages):
        if row.source_id not in barred:
            evidence[row.claim_id].append(row)

    deliverables = await present(session, job_id)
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
        .where(
            LockedPassageRow.deliverable_id.in_(ids),
            LockedPassageRow.id.not_in(await released_locks(session, job_id)),
        )
        .order_by(LockedPassageRow.id)
    )
    ended_at = await history.ended_at(session, job)
    holds = CommandRow.withdrawn_at.is_(None)
    if is_final(job) and ended_at:  # what is taken back after the end counts for the next round
        holds |= CommandRow.withdrawn_at > ended_at
    said = (
        select(CommandRow)
        .where(CommandRow.job_id == job_id, CommandRow.kind.in_(_INSTRUCTIONS))
        .where(CommandRow.status != CommandStatus.SUPERSEDED, holds)
        .order_by(CommandRow.at, CommandRow.id)
    )
    decided = (  # a decision goes with the round that it opened
        select(AskAnswerRow)
        .outerjoin(CommandRow, CommandRow.id == AskAnswerRow.command_id)
        .where(AskAnswerRow.job_id == job_id, holds)
        .order_by(AskAnswerRow.at, AskAnswerRow.id)
    )
    newest_brief = (
        select(BriefRow).where(BriefRow.job_id == job_id).order_by(BriefRow.version.desc()).limit(1)
    )
    sources = await all_of(SourceRow, SourceRow.number)
    material = await items_of(session, job_id)
    parts = await history.parts(session, job_id)
    standing = await session.get(StandingWorkRow, job.standing_id) if job.standing_id else None
    return JobRecords(
        job=job,
        round=(present_round := await session.get(RoundRow, (job_id, job.round))),
        went_back_to=await history.went_back_to(session, present_round) if present_round else None,
        brief=await session.scalar(newest_brief),
        limits=limits_of(job, settings, {each.id for each in clauses if not each.active}),
        clauses=clauses,
        questions=await all_of(QuestionRow, QuestionRow.number),
        instructions=(await session.scalars(said)).all(),
        deliverables=deliverables,
        versions={row.deliverable_id: row for row in await session.scalars(current)},
        locks=(await session.scalars(locks)).all(),
        facts=await all_of(FactRow, FactRow.key),
        claims=claims,
        evidence={claim_id: tuple(rows) for claim_id, rows in evidence.items()},
        sources=sources,
        choices=await all_of(ChoiceRow, ChoiceRow.number),
        conflicts=await all_of(ConflictRow, ConflictRow.created_at, ConflictRow.id),
        every_action=await all_of(ActionRow, ActionRow.proposed_at, ActionRow.id),
        material=material,
        looks=await _looks(session, job_id, deliverables),
        parts=parts,
        read=await readings(session, job_id, material),
        reproductions=await all_of(ReproductionRow, ReproductionRow.created_at, ReproductionRow.id),
        opened=await opened_files(session, job_id, material, sources, parts),
        barred=barred,
        headline=await history.last_said(session, job, "headline"),
        report=await history.last_said(session, job, "report"),
        standing=standing,
        told=await history.told(session, standing) if standing else (),
        unreported=await history.unreported(session, job),
        spending=await history.spending(session, job_id),
        checks=await all_of(CheckRow, CheckRow.created_at, CheckRow.id),
        found_before=await history.found_before(session, job),
        ask_answers=(await session.scalars(decided)).all(),
        failed_versions=await history.failed_versions(session, job_id),
        ended_at=ended_at,
        pauses=await history.pauses(session, job),
        worked_by=await history.worked_by(session, job),
    )


async def _looks(
    session: AsyncSession, job_id: str, deliverables: Sequence[DeliverableRow]
) -> dict[str, str]:
    promised = {each.look_file_id for each in deliverables if each.look_file_id}
    if not promised:
        return {}
    items = await items_of(session, job_id, also_replaced=True)
    now = {file_id: in_its_place(items, file_id) for file_id in promised}
    return {file_id: item.file.sha256 for file_id, item in now.items() if item}


async def outcome_row(session: AsyncSession, job: JobRow, number: int) -> OutcomeRow | None:
    """Of the round with that number."""
    return await session.scalar(
        select(OutcomeRow).where(OutcomeRow.job_id == job.id, OutcomeRow.round == number)
    )
