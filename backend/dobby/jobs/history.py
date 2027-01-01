"""The rounds of a job, for whoever reads them. Nothing here changes anything."""

import asyncio
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from dobby.choices.reading import text_says
from dobby.choices.view import as_contract
from dobby.contract import (
    Brief,
    ChangedPassages,
    Check,
    Choice,
    Clause,
    CommandKind,
    CommandStatus,
    Limits,
    Outcome,
    Round,
    RoundDetail,
    RoundStatus,
)
from dobby.contract import Conflict as Disagreement
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, NotFound
from dobby.deliverables.passages import changed_paragraphs
from dobby.deliverables.present import present
from dobby.store.blobs import Blobs
from dobby.store.job_state import worked_in_round
from dobby.store.session import Database
from dobby.store.tables import (
    AskAnswerRow,
    Base,
    BriefRow,
    CheckRow,
    ChoiceRow,
    ClauseRow,
    CommandRow,
    ConflictRow,
    DeliverableVersionRow,
    JobBudgetRow,
    JobFileRow,
    JobRow,
    OutcomeRow,
    RoundRow,
    SourceRow,
)

from .asked import with_answers
from .snapshots import read_back

_INSTRUCTIONS = (CommandKind.STEER, CommandKind.REVISE)
_REMEMBERED = 2_000  # comparisons


class RoundHistory:
    def __init__(self, database: Database, clock: Clock, blobs: Blobs) -> None:
        self._database = database
        self._clock = clock
        self._blobs = blobs
        # Versions never change, so two of them are compared once. By their hashes.
        self._compared: dict[tuple[str, str], tuple[int, int, list[str]]] = {}

    async def of_job(self, job_id: str) -> list[Round]:
        """All of them, the first one first."""
        async with self._database.session() as session:
            job = await session.get_one(JobRow, job_id)
            records = await _load(session, job)
            budget = await session.get(JobBudgetRow, job_id)
        found = [_round(job, row, records) for row in records.rounds]
        for each, row in zip(found, records.rounds, strict=True):
            if row.status == RoundStatus.OPEN:
                each.model = job.model
                each.working_seconds = round(worked_in_round(job, self._clock.now()))
                if budget:
                    each.spent_usd = budget.spent_usd - budget.round_from_usd
            after = records.versions if row.status == RoundStatus.OPEN else row.versions_after
            each.files = await self._changed_files(row.versions_before, after, records.texts)
        return found

    async def detail(self, job_id: str, number: int) -> RoundDetail:
        """A round as it was when it ended, which nobody can change."""
        rounds = await self.of_job(job_id)
        summary = next((each for each in rounds if each.number == number), None)
        if summary is None:
            raise NotFound(f"This job has no round {number}.")
        async with self._database.session() as session:
            row = await session.get_one(RoundRow, (job_id, number))
            if row.closed_at is None:
                raise Conflict(f"Round {number} is still under way. The job shows it as it is.")
            sources = await session.scalars(
                select(SourceRow.number)
                .where(SourceRow.job_id == job_id, SourceRow.retrieved_at <= row.closed_at)
                .order_by(SourceRow.number)
            )
            return RoundDetail(
                **dict(summary),
                brief=await _brief_of(session, row, row.closed_at),
                limits=Limits.model_validate(row.limits),
                checks=[Check.model_validate(_row(CheckRow, check)) for check in row.checks],
                choices=await self._choices(session, row),
                conflicts=[
                    Disagreement.model_validate(_row(ConflictRow, each)) for each in row.conflicts
                ],
                versions=row.versions_after,
                sources=list(sources),
            )

    async def _choices(self, session: AsyncSession, row: RoundRow) -> list[Choice]:
        """As they stood, held against what the files said then."""
        if not row.choices:
            return []
        version = DeliverableVersionRow
        stored = await session.execute(
            select(version.deliverable_id, version.number, version.text_sha256).where(
                version.deliverable_id.in_(row.versions_after), version.text_sha256.is_not(None)
            )
        )
        shas = [sha for id_, number, sha in stored if sha and row.versions_after[id_] == number]
        texts = [await self._blobs.get_text(sha) for sha in shas]
        choices = [_row(ChoiceRow, {"id": id_} | each) for id_, each in row.choices.items()]
        return [as_contract(each, text_says(each, texts)) for each in choices]

    async def _changed_files(
        self, before: dict[str, int], after: dict[str, int], texts: _Texts
    ) -> list[ChangedPassages]:
        changed = []
        for deliverable_id, number in after.items():
            earlier = before.get(deliverable_id) or None
            if not number or number == earlier:
                continue
            old, new = texts.get((deliverable_id, earlier)), texts.get((deliverable_id, number))
            if old and old == new:
                continue  # the same content again, such as after going back
            count, of, first = await self._compare(old, new) if new else (0, 0, [])
            changed.append(
                ChangedPassages(
                    deliverable_id=deliverable_id,
                    before=earlier,
                    after=number,
                    changed=count,
                    of=of,
                    first=first,
                )
            )
        return changed

    async def _compare(self, old: str | None, new: str) -> tuple[int, int, list[str]]:
        key = (old or "", new)
        if key not in self._compared:
            before = await self._blobs.get_text(old) if old else ""
            found = await asyncio.to_thread(
                changed_paragraphs, before, await self._blobs.get_text(new)
            )
            if len(self._compared) >= _REMEMBERED:
                self._compared.pop(next(iter(self._compared)))
            self._compared[key] = found
        return self._compared[key]


type _Texts = dict[tuple[str, int | None], str]  # deliverable and version: where its words are


@dataclass(frozen=True)
class _Records:
    """What all rounds of a job are read from, loaded once."""

    rounds: Sequence[RoundRow]
    commands: dict[int, list[CommandRow]]  # by round, without those that another overtook
    clauses: Sequence[ClauseRow]
    outcomes: dict[int, OutcomeRow]
    answers: dict[int, list[AskAnswerRow]]  # by round, what was decided about its result
    materials: Sequence[JobFileRow]
    versions: dict[str, int]  # of what there is now
    texts: _Texts


async def _load(session: AsyncSession, job: JobRow) -> _Records:
    async def rows[T](table: type[T], *order: object) -> Sequence[T]:
        query = select(table).where(table.job_id == job.id).order_by(*order)  # ty: ignore
        return (await session.scalars(query)).all()

    commands: dict[int, list[CommandRow]] = defaultdict(list)
    for command in await rows(CommandRow, CommandRow.number):
        if command.kind in _INSTRUCTIONS and command.status != CommandStatus.SUPERSEDED:
            commands[command.round].append(command)
    answers: dict[int, list[AskAnswerRow]] = defaultdict(list)
    for answer in await rows(AskAnswerRow, AskAnswerRow.at):
        answers[answer.round].append(answer)
    row = RoundRow
    states = (
        row.clauses,
        row.answers,
        row.locks,
        row.facts,
        row.materials,
        row.checks,
        row.choices,
        row.conflicts,
    )
    of_job = select(RoundRow).where(RoundRow.job_id == job.id).order_by(RoundRow.number)
    # The page reads this every few seconds. How everything stood is for whoever opens a round.
    rounds = (await session.scalars(of_job.options(*map(defer, states)))).all()
    versions = {each.id: each.current_version for each in await present(session, job.id)}
    mentioned = {key for row in rounds for key in (*row.versions_before, *row.versions_after)}
    row = DeliverableVersionRow
    texts = await session.execute(
        select(row.deliverable_id, row.number, row.text_sha256).where(
            row.deliverable_id.in_(mentioned | versions.keys()), row.text_sha256.is_not(None)
        )
    )
    return _Records(
        rounds=rounds,
        commands=commands,
        clauses=await rows(ClauseRow, ClauseRow.number),
        outcomes={each.round: each for each in await rows(OutcomeRow, OutcomeRow.round)},
        answers=answers,
        materials=await rows(JobFileRow, JobFileRow.added_at),
        versions=versions,
        texts={(deliverable_id, number): sha for deliverable_id, number, sha in texts if sha},
    )


def _round(job: JobRow, row: RoundRow, records: _Records) -> Round:
    said = records.commands.get(row.number, [])
    opened_by = next((each for each in said if each.id == row.command_id), None)
    ids = {each.id for each in said}
    following = next((each for each in records.rounds if each.number > row.number), None)
    until = following.opened_at if following else None
    outcome = records.outcomes.get(row.number)
    return Round(
        number=row.number,
        status=row.status,
        by=row.by,
        opened_at=row.opened_at,
        closed_at=row.closed_at,
        from_round=row.from_round,
        command_id=row.command_id,
        text=(opened_by.text if opened_by else "") if row.number > 1 else job.request,
        instructions=[each.id for each in said if each.id != row.command_id],
        lines=[
            clause.number
            for clause in records.clauses
            if clause.round == row.number
            or any(later["command_id"] in ids for later in clause.changed_by)
        ],
        materials=[
            item.letter
            for item in records.materials
            if item.added_at >= row.opened_at and (until is None or item.added_at < until)
        ],
        # What stands for a round that was set aside is the result before it.
        outcome=_as_answered(outcome, records.answers.get(row.number, []))
        if outcome and row.status == RoundStatus.DONE
        else None,
        model=row.model,
        spent_usd=row.spent_usd,
        working_seconds=round(row.working_seconds),
    )


def _as_answered(row: OutcomeRow, answers: Sequence[AskAnswerRow]) -> Outcome:
    outcome = Outcome.model_validate(row)
    outcome.digest = with_answers(outcome.digest, answers)
    return outcome


async def _brief_of(session: AsyncSession, row: RoundRow, ended: datetime) -> Brief:
    brief = Brief(
        clauses=[Clause.model_validate(_row(ClauseRow, clause)) for clause in row.clauses]
    )
    agreed = await session.scalar(
        select(BriefRow)
        .where(BriefRow.job_id == row.job_id, BriefRow.created_at <= ended)
        .order_by(BriefRow.version.desc())
        .limit(1)
    )
    if agreed is not None:
        brief.version, brief.purpose = agreed.version, agreed.purpose
        brief.audience, brief.success = agreed.audience, agreed.success
    return brief


def _row[Row: Base](table: type[Row], stored: dict[str, Any]) -> Row:
    return table(**read_back(table, stored))
