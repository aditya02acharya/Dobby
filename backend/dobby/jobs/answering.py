"""What a person decides about a result, until the next round makes it.

An answer that closes something without a change of the work counts at once, and may make the job
complete. Everything else is kept until somebody starts the changes, so that several questions
lead to one round.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.checks import Checks, Gate
from dobby.checks.decided import act_of, reason_of, waits_for_a_round
from dobby.checks.matters import NOTHING_AGREED
from dobby.checks.records import outcome_row
from dobby.checks.words import listed
from dobby.contract import (
    Act,
    Ask,
    AskAnswer,
    Command,
    CommandCreate,
    CommandKind,
    Digest,
    JobStatus,
    MaterialIn,
    Person,
    RoundCreate,
    SaidLater,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid
from dobby.organisation.access import Authority, require_job
from dobby.sources.materials import Materials, require_own
from dobby.standing.answers import keep, take_back
from dobby.store.events import EventLog
from dobby.store.job_state import is_final
from dobby.store.session import Database
from dobby.store.tables import (
    AskAnswerRow,
    ClauseRow,
    CommandRow,
    ConflictRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
    RoundRow,
)
from dobby.store.tables.base import JsonDict

from .agreement import agree_on, say_later
from .command_view import command_of
from .commands import Commands
from .next_round import instruction
from .rounds import Rounds

_CHANGED = "What is open has changed. Reload the page."
_ELSEWHERE = frozenset({Act.GO_ON, Act.HAPPENED, Act.DID_NOT_HAPPEN})


class Answers:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        checks: Checks,
        gate: Gate,
        commands: Commands,
        rounds: Rounds,
        materials: Materials,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._checks = checks
        self._gate = gate
        self._commands = commands
        self._rounds = rounds
        self._materials = materials

    async def answer(self, job_id: str, ask_id: str, wanted: AskAnswer, person: Person) -> None:
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            given = await _answer_to(session, job, ask_id)
            if given and not _is_same(given, wanted):
                raise Conflict(f"{given.by} has answered this already.")
            if given is None:
                await self._keep(session, job, ask_id, wanted, person)
        # Also when it was pressed twice: the first time may not have come this far.
        await self._gate.reconsider(job_id)

    async def _keep(
        self, session: AsyncSession, job: JobRow, ask_id: str, wanted: AskAnswer, person: Person
    ) -> None:
        outcome = await _decided(session, job)
        asked = _find(await self._digest(job, outcome), ask_id)
        _require_sense(job, asked, wanted)
        files = await require_own(session, person, [each.file_id for each in wanted.materials])
        left = await self._gate.left_open(job.id, outcome.ended_by)
        row = AskAnswerRow(
            job_id=job.id,
            round=job.round,
            ask_id=ask_id,
            asked=asked.model_dump(mode="json"),
            answer=wanted.answer,
            words=wanted.words.strip(),
            materials=[each.model_dump(mode="json") for each in wanted.materials],
            for_later_runs=wanted.for_later_runs,
            before={
                "found": {each: left.findings.get(each) for each in asked.covers},
                "files": [files[each.file_id].name for each in wanted.materials],
            },
            by=person.name,
            at=self._clock.now(),
        )
        session.add(row)
        row.before = row.before | await self._close(session, job, asked, row, person)
        job.updated_at = row.at
        data = {"ask_id": ask_id, "act": act_of(row)}
        await self._events.append(session, job.id, "ask.answered", data, person.name)

    async def undo(self, job_id: str, ask_id: str, person: Person) -> None:
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            row = await _answer_to(session, job, ask_id)
            if not is_final(job) or (row and row.command_id):
                raise Conflict(_CHANGED)
            if row is not None:
                await self._forget(session, job, row, person)
            else:
                _find(await self._digest(job, await _decided(session, job)), ask_id)
        await self._gate.reconsider(job_id)  # as above

    async def _forget(
        self, session: AsyncSession, job: JobRow, row: AskAnswerRow, person: Person
    ) -> None:
        await self._open_again(session, job, row, person)
        outcome = await _decided(session, job)
        stored = Digest.model_validate(outcome.digest)
        if outcome.digest_basis and all(each.id != row.ask_id for each in stored.asks):
            # In the words they saw, if what was found still stands.
            stored.asks.insert(0, Ask.model_validate(row.asked))
            outcome.digest = stored.model_dump(mode="json")
        await session.delete(row)
        job.updated_at = self._clock.now()
        data = {"ask_id": row.ask_id}
        await self._events.append(session, job.id, "ask.taken_back", data, person.name)

    async def start(self, job_id: str, wanted: RoundCreate, person: Person) -> Command:
        """One round for everything that was decided and all that is still to do."""
        revise = CommandCreate(kind=CommandKind.REVISE, text="Go on.", limits=wanted.limits)
        terms = await self._rounds.vet(job_id, revise, person)
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            if not is_final(job):  # pressed twice, or somebody else was quicker
                return await command_of(session, await _that_opened(session, job))
            outcome = await _decided(session, job)
            rows = await _answers(session, job)
            waiting = [each for each in rows if waits_for_a_round(each)]
            text = instruction(await self._digest(job, outcome), rows, outcome.ended_by)
            revise = revise.model_copy(update={"text": text})
            command = await self._commands.send_within(session, job, revise, person, terms)
            stored = await session.get_one(CommandRow, command.id)
            for row in waiting:
                await self._take_up(session, job, row, stored, person)
            await session.flush()
            return await command_of(session, stored)

    async def _digest(self, job: JobRow, outcome: OutcomeRow) -> Digest:
        if outcome.digest_basis:
            return Digest.model_validate(outcome.digest)
        return await self._gate.read_digest(job.id)

    async def _close(
        self, session: AsyncSession, job: JobRow, asked: Ask, row: AskAnswerRow, person: Person
    ) -> JsonDict:
        """What the answer settles. Returns how it was before."""
        before: JsonDict = {}
        reason, is_settled = reason_of(row), act_of(row) == Act.SETTLE
        if is_settled and (checks := _covered(asked, "check")):
            before["checks"] = await self._checks.accept_within(
                session, job, checks, reason, person
            )
        for id_ in _covered(asked, "conflict") if is_settled else ():
            conflict = await session.get(ConflictRow, id_)
            if conflict is not None and not conflict.resolved:
                before.setdefault("conflicts", []).append(id_)
                conflict.resolved, conflict.settled_by = True, person.name
                conflict.resolution = reason
                data = {"conflict_id": id_, "resolved": True}
                await self._events.append(session, job.id, "conflict.found", data, person.name)
        for id_ in _covered(asked, "question"):
            question = await session.get(QuestionRow, id_)
            if question is not None and question.answer is None:
                before.setdefault("questions", []).append(id_)
                question.answer, question.agreed = _said(asked, row), is_settled
                question.answered_by, question.answered_at = person.name, row.at
                data = {"question_id": id_}
                await self._events.append(session, job.id, "question.answered", data, person.name)
        if row.for_later_runs:
            before["kept"] = await keep(session, job, asked.text, _said(asked, row), person, row.at)
        return before

    async def _open_again(
        self, session: AsyncSession, job: JobRow, row: AskAnswerRow, person: Person
    ) -> None:
        before = row.before
        await self._checks.take_back_within(session, job.id, before.get("checks", {}), person)
        for id_ in before.get("conflicts", []):
            conflict = await session.get_one(ConflictRow, id_)
            conflict.resolved, conflict.resolution, conflict.settled_by = False, "", ""
            data = {"conflict_id": id_, "resolved": False}
            await self._events.append(session, job.id, "conflict.found", data, person.name)
        for id_ in before.get("questions", []):
            question = await session.get_one(QuestionRow, id_)
            question.answer = question.answered_by = question.answered_at = None
            question.agreed = False
        if "kept" in before:
            asked = Ask.model_validate(row.asked)
            await take_back(session, job, asked.text, before["kept"], person)

    async def _take_up(
        self,
        session: AsyncSession,
        job: JobRow,
        row: AskAnswerRow,
        command: CommandRow,
        person: Person,
    ) -> None:
        row.command_id = command.id
        asked = Ask.model_validate(row.asked)
        for clause_id in asked.clause_ids:
            clause = await session.get(ClauseRow, clause_id)
            if clause is not None and clause.active:
                said = SaidLater(command_id=command.id, words=f"{asked.text} {_said(asked, row)}")
                await say_later(session, self._events, job, clause, said, row.by, command.at)
        if NOTHING_AGREED in asked.covers:
            said = row.words or f"It is as {listed(row.before['files'])} says."
            await agree_on(session, self._events, job, said, row.by, command.at)
        materials = [MaterialIn.model_validate(each) for each in row.materials]
        command.materials_added = [
            *command.materials_added,
            *await self._materials.add(
                session,
                job,
                materials,
                person,
                command_id=command.id,
                vetted=[each.file_id for each in materials],
            ),
        ]


def _said(asked: Ask, row: AskAnswerRow) -> str:
    label = asked.answers[row.answer].label if row.answer is not None else ""
    return " ".join(filter(None, (label, row.words, *row.before["files"])))


def _covered(asked: Ask, kind: str) -> list[str]:
    return [each.partition(":")[2] for each in asked.covers if each.startswith(f"{kind}:")]


def _find(digest: Digest, ask_id: str) -> Ask:
    asked = next((each for each in digest.asks if each.id == ask_id), None)
    if asked is None:
        raise Conflict(_CHANGED)
    return asked


def _require_sense(job: JobRow, asked: Ask, wanted: AskAnswer) -> None:
    if wanted.for_later_runs and wanted.materials:
        raise Invalid(
            "Later runs would not have the file that comes with this answer. Say it in words, "
            "or let it count for this run only."
        )
    if wanted.for_later_runs and job.standing_id is None:
        raise Invalid("This job is not part of work that repeats, so there are no later runs.")
    if wanted.answer is None:
        return
    if wanted.answer >= len(asked.answers):
        raise Conflict(_CHANGED)
    chosen = asked.answers[wanted.answer]
    if chosen.act in _ELSEWHERE:
        raise Invalid("This answer is not kept with the others. Reload the page.")
    if chosen.act == Act.HAND_OVER and not (chosen.does or wanted.words or wanted.materials):
        raise Invalid("Write what the work should use, or hand over a file.")


def _is_same(row: AskAnswerRow, wanted: AskAnswer) -> bool:
    files = [each.file_id for each in wanted.materials]
    given = (row.answer, row.words, [each["file_id"] for each in row.materials])
    return given == (wanted.answer, wanted.words.strip(), files)


async def _answers(session: AsyncSession, job: JobRow) -> list[AskAnswerRow]:
    """Of the present round, in their order."""
    query = select(AskAnswerRow).where(
        AskAnswerRow.job_id == job.id, AskAnswerRow.round == job.round
    )
    return list(await session.scalars(query.order_by(AskAnswerRow.at, AskAnswerRow.id)))


async def _answer_to(session: AsyncSession, job: JobRow, ask_id: str) -> AskAnswerRow | None:
    return next((each for each in await _answers(session, job) if each.ask_id == ask_id), None)


async def _decided(session: AsyncSession, job: JobRow) -> OutcomeRow:
    outcome = await outcome_row(session, job, job.round) if is_final(job) else None
    if outcome is None or job.status == JobStatus.CANCELLED:
        raise Conflict(_CHANGED)
    return outcome


async def _that_opened(session: AsyncSession, job: JobRow) -> CommandRow:
    row = await session.get(RoundRow, (job.id, job.round))
    command = await session.get(CommandRow, row.command_id) if row and row.command_id else None
    if command is None:
        raise Conflict("This job is still under way.")
    return command
