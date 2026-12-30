"""Planning, running, listing and waiving checks."""

import asyncio
import re
from collections.abc import Sequence

from dobby.contract import FINAL_STATUSES, Check, CheckStatus, JobStatus, Person, Phase
from dobby.core.errors import Conflict, Invalid, NotFound, Unavailable
from dobby.jobs.state import move
from dobby.organisation.access import Authority, require_job
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import CheckRow, JobRow

from .basis import basis
from .context import Bench, CheckContext, Round
from .gate import Gate
from .plan import PlannedCheck, planned_checks
from .records import JobRecords, load
from .registry import CheckResult, Registry, Stage
from .reviewing import choose_reviewer
from .running import make
from .words import shown

type _Checks = list[Check]  # a method below is called `list`
type _Words = list[str]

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

    async def run(self, job_id: str, *, patient: bool = False) -> _Checks:
        """Plan, run what is due and return every check.

        With `patient`, raises `Unavailable` at the end when something that a check needs was down.
        Running it again later then makes only the checks that are still missing.
        """
        await self.plan(job_id)
        down: list[str] = []
        for stage in Stage:
            down += await self._run_stage(job_id, stage)
        # A review can find a conflict, and a person can edit a file, that a result did not know of.
        for stage in Stage:
            down += await self._run_stage(job_id, stage, only_stale=True)
        if down and patient:
            raise Unavailable(down[0])
        return await self.list(job_id)

    async def list(self, job_id: str) -> _Checks:
        """Every check as it stands now. A result that something has overtaken shows as stale."""
        planned = planned_checks(self._registry, await self._records(job_id))
        return [shown(each, each.row) for each in planned if each.row]

    async def waive(self, job_id: str, check_id: str, reason: str, person: Person) -> Check:
        """A person accepts the gap. A finished job is decided again."""
        reason = " ".join(reason.split())
        if not re.search(r"\w", reason):
            raise Invalid("Say in a few words why this gap is acceptable.")
        settings = await self._preferences.get()
        async with self._database.session() as session:
            await require_job(session, person, job_id, Authority.VIEW, lock=True)
            records = await load(session, settings, job_id)
            planned = self._find(records, check_id)
            await require_job(session, person, job_id, planned.checker.waive_needs)
            if planned.status == CheckStatus.PASSED:
                raise Conflict("This check passed, so there is nothing to accept.")
            if planned.status == CheckStatus.RUNNING and records.job.status == JobStatus.RUNNING:
                raise Conflict("This check is running. Wait for its result, then decide.")
            row = _row(planned)
            row.status = CheckStatus.WAIVED
            row.basis = planned.basis  # the work as it is now; a later change needs a new decision
            row.version = planned.subject.version
            row.waived_by, row.waived_reason = person.name, reason
            data = {"check_id": check_id, "status": row.status, "reason": reason}
            await self._events.append(session, job_id, "check.finished", data, person.name)
        await self._gate.reconsider(job_id)
        return await self._one(job_id, check_id)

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

    async def _run_stage(self, job_id: str, stage: Stage, *, only_stale: bool = False) -> _Words:
        """Every check of a stage looks at the same records, so they may share what they read.

        Returns what did not answer, in words.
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
        down: list[str] = []

        async def one(each: PlannedCheck, row: CheckRow) -> None:
            async with room:
                if not await self._mark_running(job_id, row):
                    return
                ctx = CheckContext(self._bench, shared, row.id, each.subject, reviewer, measured)
                result = await make(each.checker, ctx)
                if result.may_answer_later:
                    down.append(result.summary)
                await self._record(job_id, each, row.id, result)

        try:
            async with asyncio.TaskGroup() as tasks:
                for each in planned:
                    due = each.status == CheckStatus.STALE if only_stale else each.is_due
                    if each.row and due and each.checker.stage == stage:
                        tasks.create_task(one(each, each.row))
        finally:
            await shared.end()
        return down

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

    async def _record(
        self, job_id: str, looked_at: PlannedCheck, check_id: str, result: CheckResult
    ) -> None:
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
            row.resolution = result.resolution
            row.reviewer = result.reviewer
            row.same_model_review = result.same_model_review
            row.waived_by = row.waived_reason = None
            row.ran_at = self._clock.now()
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

    async def _one(self, job_id: str, check_id: str) -> Check:
        checks: Sequence[Check] = await self.list(job_id)
        return next(check for check in checks if check.id == check_id)


def _row(planned: PlannedCheck) -> CheckRow:
    if planned.row is None:
        raise ValueError("The check has no row.")
    return planned.row
