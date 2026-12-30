"""The completion gate: the only writer of final statuses.

`complete` is computed, never declared. The gate works out for itself which checks the job needs,
what each stored result is worth now, and what else is open. It reads no text an agent wrote.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    ActionStatus,
    CheckStatus,
    EndedBy,
    Gap,
    JobStatus,
    Outcome,
    Phase,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.jobs.guesses import open_guesses
from dobby.jobs.state import move
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, OutcomeRow

from .disclosures import Looked, disclosures, looked
from .plan import PlannedCheck, planned_checks
from .proved import not_tried, shown
from .records import JobRecords, load
from .registry import Registry
from .words import effect, gap, headline, quoted, summary, worst_first

_ALL_SEEN = Looked()


class Gate:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        preferences: Preferences,
        registry: Registry,
        clock: Clock,
    ) -> None:
        self._database = database
        self._events = events
        self._preferences = preferences
        self._registry = registry
        self._clock = clock

    async def preview(self, job_id: str) -> Outcome:
        """What the gate would decide now. Writes nothing."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            return await self._judge(session, await load(session, settings, job_id))

    async def decide(
        self, job_id: str, *, epoch: int | None = None, ended_by: EndedBy = EndedBy.HANDED_IN
    ) -> Outcome:
        """Decide, record the outcome of this round and finish the job.

        `ended_by` says why the work stopped, which only the engine knows. `epoch` is the caller's
        claim on the job; a worker that lost its lease gets `Conflict`. Read the inbox first: an
        instruction that was not applied is a gap.
        """
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            if epoch is not None and records.job.epoch != epoch:
                raise Conflict("Another worker has taken over this job.")
            outcome = await self._judge(session, records, ended_by)
            await self._write(session, records.job, outcome)
        return outcome

    async def cancel(self, job_id: str, *, by: str) -> Outcome:
        """Finish as cancelled, saying what cannot be undone and what may still cost money."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            outcome = await self._judge(session, records, EndedBy.CANCELLED)
            await self._write(session, records.job, outcome, by)
        return outcome

    async def reconsider(self, job_id: str) -> Outcome | None:
        """Decide a finished job again, because a person waived a check, settled an action or
        edited the result. None when the job is not finished, or was cancelled."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            job = records.job
            if job.status not in FINAL_STATUSES or job.status == JobStatus.CANCELLED:
                return None
            before = await _outcome_of(session, job)
            ended_by = before.ended_by if before else EndedBy.HANDED_IN
            outcome = await self._judge(session, records, ended_by)
            finished_at = job.finished_at
            await self._write(session, job, outcome)
            job.finished_at = finished_at  # the work ended then, whatever is decided about it now
        return outcome

    async def _judge(
        self,
        session: AsyncSession,
        records: JobRecords,
        ended_by: EndedBy = EndedBy.HANDED_IN,
    ) -> Outcome:
        planned = planned_checks(self._registry, records)
        seen = await looked(session, records.job.id)
        return judge(records, planned, at=self._clock.now(), seen=seen, ended_by=ended_by)

    async def _write(
        self, session: AsyncSession, job: JobRow, outcome: Outcome, actor: str = "engine"
    ) -> None:
        values = outcome.model_dump(mode="json", include={"gaps", "guesses"})
        row = await _outcome_of(session, job)
        if row is None:
            row = OutcomeRow(
                job_id=job.id,
                round=job.round,
                status=outcome.status,
                headline=outcome.headline,
                decided_at=outcome.decided_at,
            )
            session.add(row)
        row.status, row.headline, row.summary = outcome.status, outcome.headline, outcome.summary
        row.ended_by, row.sent = outcome.ended_by, outcome.sent
        row.gaps, row.guesses = values["gaps"], values["guesses"]
        row.disclosures = outcome.disclosures
        row.shown, row.not_tried = outcome.shown, outcome.not_tried
        row.decided_at = outcome.decided_at

        job.headline, job.activity = outcome.headline, ""
        job.stall = None
        if job.phase != Phase.DONE:
            job.phase = Phase.DONE
            await self._events.append(session, job.id, "job.phase", {"phase": job.phase}, actor)
        await move(session, self._events, job, outcome.status, at=outcome.decided_at, actor=actor)
        data = {
            "status": outcome.status,
            "headline": outcome.headline,
            "round": job.round,
            "gaps": len(outcome.gaps),
        }
        await self._events.append(session, job.id, "outcome", data, actor)


async def _outcome_of(session: AsyncSession, job: JobRow) -> OutcomeRow | None:
    return await session.scalar(
        select(OutcomeRow).where(OutcomeRow.job_id == job.id, OutcomeRow.round == job.round)
    )


def judge(
    records: JobRecords,
    planned: list[PlannedCheck],
    *,
    at: datetime,
    seen: Looked = _ALL_SEEN,
    ended_by: EndedBy = EndedBy.HANDED_IN,
) -> Outcome:
    """The decision, as a function of the records."""
    open_checks = worst_first(each for each in planned if not each.is_closed)
    matters = _open_matters(records)
    if ended_by == EndedBy.CANCELLED:
        status = JobStatus.CANCELLED
    elif planned and not open_checks and not matters and _useful(records, planned):
        status = JobStatus.COMPLETE
    else:
        status = JobStatus.PARTIAL if _useful(records, planned) else JobStatus.BLOCKED
    proved = shown(planned)
    guesses = open_guesses(
        records.clauses, records.questions, records.claims, records.evidence, records.material
    )
    waived = sum(each.status == CheckStatus.WAIVED for each in planned)
    return Outcome(
        status=status,
        headline=headline(status, open_checks, len(matters), waived),
        ended_by=ended_by,
        summary=summary(records, planned, proved),
        gaps=[*matters, *(gap(each) for each in open_checks)],
        guesses=guesses,
        sent=[each.id for each in records.actions if each.status == ActionStatus.CONFIRMED],
        disclosures=disclosures(records, planned, seen, guesses),
        shown=proved,
        not_tried=not_tried(planned),
        decided_at=at,
    )


def _useful(records: JobRecords, planned: Sequence[PlannedCheck]) -> bool:
    """Whether a person has something: a file that opens, or an effect they can rely on."""
    broken = {
        each.subject.deliverable.id
        for each in planned
        if each.checker.proves_useful
        and each.status == CheckStatus.FAILED
        and each.subject.deliverable
    }
    written = any(
        version.size_bytes > 0 and deliverable_id not in broken
        for deliverable_id, version in records.versions.items()
    )
    return written or any(each.status == ActionStatus.CONFIRMED for each in records.actions)


def _open_matters(records: JobRecords) -> list[Gap]:
    """What stands in the way of `complete` besides checks. Nobody can waive these."""
    return [
        *_nothing_agreed(records),
        *_questions(records),
        *_unsettled_actions(records),
        *_unread_instructions(records),
    ]


def _nothing_agreed(records: JobRecords) -> list[Gap]:
    gaps = []
    if not records.is_direct and not any(clause.required for clause in records.active_clauses):
        gaps.append(
            Gap(
                text="No requirement was agreed, so there is nothing to hold the result to.",
                resolution="the brief has at least one requirement",
            )
        )
    if not records.deliverables:
        gaps.append(Gap(text="Nothing was delivered.", resolution="there is a result to check"))
    return gaps


def _questions(records: JobRecords) -> list[Gap]:
    return [
        Gap(text=f"This question is still open: {quoted(row.text)}", resolution="it is answered")
        for row in records.questions
        if row.is_awaited
    ]


def _unsettled_actions(records: JobRecords) -> list[Gap]:
    gaps = []
    for action in records.actions:
        what = effect(action)
        match action.status:
            case ActionStatus.UNKNOWN | ActionStatus.EXECUTING:
                gaps.append(
                    Gap(
                        text=f"Nobody knows whether this happened: {what}.",
                        resolution="somebody has looked and says whether it happened",
                    )
                )
            case ActionStatus.PROPOSED:
                gaps.append(
                    Gap(
                        text=f"This waits for approval and has not happened: {what}.",
                        resolution="it is approved and confirmed, or declined",
                    )
                )
            case ActionStatus.APPROVED:
                gaps.append(
                    Gap(
                        text=f"This was approved and has not happened yet: {what}.",
                        resolution="it is confirmed",
                    )
                )
            case _:
                pass
    # The end of the job closes what is open, which must not make the gap go away.
    gaps += [
        Gap(
            text=f"The job ended before this could happen: {effect(action)}.",
            resolution="you send the job back to work and it is approved and confirmed",
        )
        for action in records.abandoned_actions
        if records.cut_short(action)
    ]
    return gaps


def _unread_instructions(records: JobRecords) -> list[Gap]:
    return [
        Gap(
            text=f"This instruction has not been taken into account: {quoted(row.text)}",
            resolution="the work has followed it",
        )
        for row in records.waiting_instructions
        if row.text.strip()
    ]
