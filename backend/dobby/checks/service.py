"""Planning, running, listing and waiving checks."""

import asyncio
import re
from collections.abc import Collection, Mapping, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import FINAL_STATUSES, Check, CheckStatus, Digest, JobStatus, Person, Phase
from dobby.core.errors import Conflict, DobbyError, Invalid, NotFound, Unavailable
from dobby.organisation.access import Authority, require_job
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.job_state import move
from dobby.store.session import Database
from dobby.store.tables import CheckRow, JobRow
from dobby.store.tables.base import JsonDict

from .basis import basis
from .causes import are_one_cause, causes
from .context import Bench, CheckContext, Round
from .gate import Gate
from .plan import PlannedCheck, planned_checks
from .records import JobRecords, load, outcome_row
from .registry import CheckResult, Registry, Stage, Watch
from .reviewing import choose_reviewer
from .running import make
from .words import shown, two_readings

type _Checks = list[Check]  # a method below is called `list`
type _Missing = list[DobbyError]

_DECIDED = ("status", "basis", "version", "waived_by", "waived_reason")
_AT_ONCE = {Stage.CODE: 4, Stage.SANDBOX: 2, Stage.REVIEW: 4}


class Checks:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        preferences: Preferences,
        registry: Registry,
        gate: Gate,
        bench: Bench,
    ) -> None:
        self._database = database
        self._events = events
        self._preferences = preferences
        self._registry = registry
        self._gate = gate
        self._bench = bench
        self._clock = bench.clock

    async def plan(self, job_id: str) -> _Checks:
        """Bring the rows in line with the job: add, remove, and mark what is stale. Repeatable."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            planned = planned_checks(self._registry, records)
            added, stale = [], []
            for each in planned:
                if each.row is None:
                    row = self._new_row(each)
                    session.add(row)
                    added.append(row.id)
                    continue
                each.row.name, each.row.description = each.name, each.description
                if each.status == CheckStatus.STALE != each.row.status:
                    each.row.status = CheckStatus.STALE
                    stale.append(each.row.id)
            kept = {each.row.id for each in planned if each.row}
            removed = [row for row in records.checks if row.id not in kept]
            for row in removed:
                await session.delete(row)
            if added or stale or removed:
                data = {"added": added, "stale": stale, "removed": [row.id for row in removed]}
                await self._events.append(session, job_id, "check.planned", data)
        return await self.list(job_id)

    async def run(
        self,
        job_id: str,
        *,
        patient: bool = False,
        may_wait: bool = False,
        again: Collection[str] = (),
        before_sending: bool = False,
    ) -> _Checks:
        """Plan, run what is due and return every check.

        `before_sending` leaves out those that look at what became of actions. They would object
        that nothing was sent yet, and have to be made again once it was.

        `again` are ids of failed checks to judge once more, although the work is the same: the
        agent left it as it is and says why. The reviewer is not told that. The same verdict
        stands, and two different ones mean that nobody can tell.

        With `patient`, raises `Unavailable` at the end when something that a check needs was down.
        With `may_wait`, raises what only a person can settle: money, or a model that is not there.
        Running it again later then makes only the checks that are still missing.
        """
        await self.plan(job_id)
        missing: list[DobbyError] = []
        for stage in Stage:
            missing += await self._run_stage(
                job_id, stage, again=again, before_sending=before_sending
            )
        # A review can find a conflict, and a person can edit a file, that a result did not know of.
        for stage in Stage:
            missing += await self._run_stage(
                job_id, stage, only_stale=True, before_sending=before_sending
            )
        for error in missing:
            if patient if isinstance(error, Unavailable) else may_wait:
                raise error
        return await self.list(job_id)

    async def measure(self, job_id: str) -> None:
        """Plan, and make again what code alone can check and a change has overtaken. For a job
        that has ended, where nothing may cost money."""
        await self.plan(job_id)
        await self._run_stage(job_id, Stage.CODE, only_stale=True)

    async def list(self, job_id: str) -> _Checks:
        """Every check as it stands now. A result that something has overtaken shows as stale."""
        planned = planned_checks(self._registry, await self._records(job_id))
        return [shown(each, each.row) for each in planned if each.row]

    async def closable(self, job_id: str) -> dict[str, Authority]:
        """What it takes to accept each check that can be accepted, by its name in a digest."""
        planned = planned_checks(self._registry, await self._records(job_id))
        return {
            f"check:{each.row.id}": each.checker.waive_needs
            for each in planned
            if each.row and not each.is_closed and each.status != CheckStatus.RUNNING
        }

    async def waive(
        self, job_id: str, check_id: str, reason: str, person: Person, *, also: Sequence[str] = ()
    ) -> Check:
        """A person accepts the gap, with every check in it. A finished job is decided again."""
        reason = " ".join(reason.split())
        if not re.search(r"\w", reason):
            raise Invalid("Say in a few words why this gap is acceptable.")
        settings = await self._preferences.get()
        async with self._database.session() as session:
            await require_job(session, person, job_id, Authority.VIEW, lock=True)
            records = await load(session, settings, job_id)
            wanted = list(dict.fromkeys([check_id, *also]))
            if len(wanted) > 1 and not await self._is_one_gap(session, records, wanted):
                raise Conflict("What is missing has changed meanwhile. Reload the page.")
            await self._accept(session, records, wanted, reason, person)
        await self._gate.reconsider(job_id)
        return await self._one(job_id, check_id)

    async def accept_within(
        self,
        session: AsyncSession,
        job: JobRow,
        check_ids: Sequence[str],
        reason: str,
        person: Person,
    ) -> dict[str, JsonDict]:
        """The same as part of a larger change. The caller holds the lock on `job`, and has it
        decided again. Returns what `take_back_within` needs."""
        records = await load(session, await self._preferences.get(), job.id)
        return await self._accept(session, records, check_ids, reason, person)

    async def take_back_within(
        self, session: AsyncSession, job_id: str, before: Mapping[str, JsonDict], person: Person
    ) -> None:
        for check_id, state in before.items():
            row = await session.get(CheckRow, check_id)
            if row is None or row.status != CheckStatus.WAIVED:
                continue  # its line was taken out, or somebody had it made again
            for name, value in state.items():
                setattr(row, name, value)
            data = {"check_id": check_id, "status": row.status}
            await self._events.append(session, job_id, "check.finished", data, person.name)

    async def _accept(
        self,
        session: AsyncSession,
        records: JobRecords,
        check_ids: Sequence[str],
        reason: str,
        person: Person,
    ) -> dict[str, JsonDict]:
        job_id, before = records.job.id, {}
        for id_ in check_ids:
            planned = self._find(records, id_)
            await require_job(session, person, job_id, planned.checker.waive_needs)
            if planned.status == CheckStatus.PASSED:
                raise Conflict("This check passed, so there is nothing to accept.")
            if planned.status == CheckStatus.RUNNING and records.job.status == JobStatus.RUNNING:
                raise Conflict("This check is running. Wait for its result, then decide.")
            row = _row(planned)
            before[id_] = {name: getattr(row, name) for name in _DECIDED}
            row.status = CheckStatus.WAIVED
            row.basis = planned.basis  # the work as it is now; a change needs a new decision
            row.version = planned.subject.version
            row.waived_by, row.waived_reason = person.name, reason
            data = {"check_id": id_, "status": row.status, "reason": reason}
            await self._events.append(session, job_id, "check.finished", data, person.name)
        return before

    async def rerun(self, job_id: str, check_id: str, person: Person) -> Check:
        """Ask for a check to be made again. A finished job goes back to its check phase."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            if job.status == JobStatus.CANCELLED:
                raise Conflict("This job was cancelled. Revise it to continue the work.")
            planned = self._find(await load(session, settings, job_id), check_id)
            if planned.status == CheckStatus.RUNNING and job.status == JobStatus.RUNNING:
                raise Conflict("This check is running already.")
            row = _row(planned)
            row.status = CheckStatus.NOT_RUN
            row.waived_by = row.waived_reason = None
            row.judged_again = False
            data = {"added": [], "stale": [check_id], "removed": []}
            await self._events.append(session, job_id, "check.planned", data, person.name)
            if job.status in FINAL_STATUSES:
                job.phase = Phase.CHECK
                await self._events.append(
                    session, job_id, "job.phase", {"phase": job.phase}, person.name
                )
                now = self._clock.now()
                await move(session, self._events, job, JobStatus.QUEUED, at=now, actor=person.name)
        return await self._one(job_id, check_id)

    # --- One stage ------------------------------------------------------------

    async def _run_stage(
        self,
        job_id: str,
        stage: Stage,
        *,
        only_stale: bool = False,
        again: Collection[str] = (),
        before_sending: bool = False,
    ) -> _Missing:
        """Every check of a stage looks at the same records, so they may share what they read.

        Returns what kept some of them from being made, and may not do so later.
        """
        records = await self._records(job_id)
        reviewer = choose_reviewer(records, await self._preferences.get())
        shared = Round()
        planned = planned_checks(self._registry, records)
        measured = tuple(
            shown(each, each.row)
            for each in planned
            if each.row and each.is_due is False and each.checker.stage < Stage.REVIEW
        )
        room = asyncio.Semaphore(_AT_ONCE[stage])
        missing: _Missing = []

        async def one(each: PlannedCheck, row: CheckRow) -> None:
            first = shown(each, row) if row.id in again else None  # before it is overwritten
            async with room:
                if not await self._mark_running(job_id, row):
                    return
                ctx = CheckContext(self._bench, shared, row.id, each.subject, reviewer, measured)
                result = await make(each.checker, ctx)
                if result.needs is not None:
                    missing.append(result.needs)
                if first and result.status == CheckStatus.COULD_NOT_RUN:
                    await self._put_back(job_id, row.id)  # what it said before still stands
                else:
                    await self._record(job_id, each, row.id, result, first)

        try:
            async with asyncio.TaskGroup() as tasks:
                for each in planned:
                    due = each.status == CheckStatus.STALE if only_stale else each.is_due
                    due |= each.row is not None and each.row.id in again
                    if before_sending and Watch.ACTIONS in each.checker.watches:
                        due &= each.checker.before_sending
                    if each.row and due and each.checker.stage == stage:
                        tasks.create_task(one(each, each.row))
        finally:
            await shared.end()
        return missing

    async def _mark_running(self, job_id: str, planned: CheckRow) -> bool:
        """False when it is not wanted any more: it was withdrawn, or a person accepted the gap."""
        async with self._database.session() as session:
            # The job first, like everybody who changes its checks, so that nobody waits in a ring.
            await session.get(JobRow, job_id, with_for_update={"key_share": True})
            row = await session.get(CheckRow, planned.id, with_for_update=True)
            if row is None or (
                row.status == CheckStatus.WAIVED
                and (planned.status, planned.basis) != (row.status, row.basis)
            ):
                return False
            row.status = CheckStatus.RUNNING
            await self._events.append(session, job_id, "check.started", {"check_id": row.id})
            return True

    async def _put_back(self, job_id: str, check_id: str) -> None:
        """Nobody could judge it once more."""
        async with self._database.session() as session:
            await session.get(JobRow, job_id, with_for_update={"key_share": True})
            row = await session.get(CheckRow, check_id, with_for_update=True)
            if row is not None and row.status == CheckStatus.RUNNING:
                row.status = CheckStatus.FAILED
                data = {"check_id": check_id, "status": row.status, "summary": row.summary}
                await self._events.append(session, job_id, "check.finished", data)

    async def _record(
        self,
        job_id: str,
        looked_at: PlannedCheck,
        check_id: str,
        result: CheckResult,
        first: Check | None = None,
    ) -> None:
        """`first`: what the same check said about the same work before."""
        disagree = first is not None and result.status == CheckStatus.PASSED
        if first and disagree:
            result = two_readings(first, result)
        checker = looked_at.checker
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            now = next(
                (
                    each
                    for each in planned_checks(self._registry, records)
                    if each.row and each.row.id == check_id
                ),
                None,
            )
            if now is None or now.row is None:
                return  # the clause or deliverable was withdrawn meanwhile
            row = now.row
            if row.status == CheckStatus.WAIVED:
                return  # a person decided while it ran
            # If the work changed while the check looked at it, the result is about the old work.
            unchanged = basis(checker, looked_at.subject, leaving_out=checker.settles) == basis(
                checker, now.subject, leaving_out=checker.settles
            )
            row.basis = now.basis if unchanged else looked_at.basis
            row.status = result.status
            row.version = looked_at.subject.version
            row.summary = result.summary
            row.proofs = [proof.model_dump(mode="json") for proof in result.proofs]
            row.shows, row.not_tried = result.shows, list(result.not_tried)
            row.resolution, row.lacks = result.resolution, list(result.lacks)
            row.plain, row.to_do = result.plain, result.to_do
            row.own_fault = result.own_fault
            if not disagree:  # else the fault that one of them found is still the question
                row.spots = [spot.model_dump(mode="json") for spot in result.spots]
                row.about, row.other_reading = list(result.about), result.other_reading
            row.reviewer = result.reviewer
            row.same_model_review = result.same_model_review
            row.waived_by = row.waived_reason = None
            row.ran_at = self._clock.now()
            row.judged_again = first is not None
            if first is None:
                row.objection = ""  # it was about the work as it was
            if result.status == CheckStatus.PASSED:
                row.accepted_in, row.accepted_finding = None, ""
            if result.status != CheckStatus.COULD_NOT_RUN:
                row.attempts += 1
            data = {
                "check_id": check_id,
                "runner": row.runner,
                "name": row.name,
                "status": row.status,
                "deliverable_id": row.deliverable_id,
                "clause_id": row.clause_id,
                "version": row.version,
                "versions": looked_at.subject.versions,
                "summary": row.summary,
            }
            await self._events.append(session, job_id, "check.finished", data)

    # --- Rows -------------------------------------------------------------------

    async def _records(self, job_id: str) -> JobRecords:
        settings = await self._preferences.get()
        async with self._database.session() as session:
            return await load(session, settings, job_id)

    def _new_row(self, planned: PlannedCheck) -> CheckRow:
        subject = planned.subject
        return CheckRow(
            job_id=subject.records.job.id,
            runner=planned.checker.key,
            name=planned.name,
            description=planned.description,
            method=planned.checker.method,
            clause_id=subject.clause.id if subject.clause else None,
            deliverable_id=subject.deliverable.id if subject.deliverable else None,
            created_at=self._clock.now(),
        )

    def _find(self, records: JobRecords, check_id: str) -> PlannedCheck:
        for each in planned_checks(self._registry, records):
            if each.row and each.row.id == check_id:
                return each
        raise NotFound("This job has no such check. It may have been replaced; reload the page.")

    async def _is_one_gap(
        self, session: AsyncSession, records: JobRecords, check_ids: Collection[str]
    ) -> bool:
        """By its cause, or because they were shown it as one: a model may see that two are."""
        planned = planned_checks(self._registry, records)
        if are_one_cause(causes(each for each in planned if not each.is_closed), check_ids):
            return True
        stored = await outcome_row(session, records.job, records.job.round)
        if stored is None:
            return False
        if stored.digest_basis:
            now = await self._gate.left_open(records.job.id, stored.ended_by)
            if now.basis != stored.digest_basis:
                return False  # they saw something else
            digest = Digest.model_validate(stored.digest)
        else:
            digest = await self._gate.read_digest(records.job.id)
        wanted = {f"check:{each}" for each in check_ids}
        return any(wanted <= set(each.covers) for each in (*digest.asks, *digest.still_to_do))

    async def _one(self, job_id: str, check_id: str) -> Check:
        checks: Sequence[Check] = await self.list(job_id)
        return next(check for check in checks if check.id == check_id)


def _row(planned: PlannedCheck) -> CheckRow:
    if planned.row is None:
        raise ValueError("The check has no row.")
    return planned.row
