"""The completion gate: the only writer of final statuses.

`complete` is computed, never declared. The gate works out for itself which checks the job needs,
what each stored result is worth now, and what else is open. It reads no text an agent wrote.
"""

import asyncio
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    ActionStatus,
    CheckStatus,
    CommandKind,
    CommandStatus,
    EndedBy,
    JobStatus,
    Outcome,
    Phase,
    RoundStatus,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.evidence.figures import dates, figures, spelled_figures
from dobby.jobs.guesses import open_guesses
from dobby.jobs.restoring import restore
from dobby.jobs.snapshots import close_round
from dobby.organisation.preferences import Preferences
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.job_state import move
from dobby.store.session import Database
from dobby.store.tables import CommandRow, JobRow, OutcomeRow

from .disclosures import Looked, disclosures, handed_in_with, judged_alone, looked, went_back
from .gaps import gap
from .grouping import together
from .matters import open_matters
from .plan import PlannedCheck, planned_checks
from .proved import not_tried, shown, usual
from .records import JobRecords, load
from .registry import Registry
from .words import ended, headline, summary, worst_first

_ALL_SEEN = Looked()
_NOT_MADE = frozenset({CheckStatus.NOT_RUN, CheckStatus.STALE})
_READS_THE_HEADLINE = "reader_review"


class Gate:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        preferences: Preferences,
        registry: Registry,
        clock: Clock,
        blobs: Blobs,
    ) -> None:
        self._database = database
        self._events = events
        self._preferences = preferences
        self._registry = registry
        self._clock = clock
        self._blobs = blobs

    async def preview(self, job_id: str) -> Outcome:
        """What the gate would decide now. Writes nothing."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id)
            return await self._judge(session, records, may_quote=False)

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
            # Somebody may have said so while the last checks were made.
            if stop := await _keeps_the_earlier(session, job_id):
                records, outcome = await self._back(session, records, stop)
            else:
                outcome = await self._judge(session, records, ended_by)
            await self._write(session, records, outcome)
        return outcome

    async def cancel(self, job_id: str, *, by: str) -> Outcome:
        """Finish as cancelled, saying what cannot be undone and what may still cost money. When
        the person wants to keep the result of the round before, that one stands again."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            if stop := await _keeps_the_earlier(session, job_id):
                records, outcome = await self._back(session, records, stop)
            else:
                outcome = await self._judge(session, records, EndedBy.CANCELLED)
            await self._write(session, records, outcome, by)
        return outcome

    async def _back(
        self, session: AsyncSession, records: JobRecords, stop: CommandRow
    ) -> tuple[JobRecords, Outcome]:
        """Everything as the round before ended, with its outcome. Nothing is judged anew: it is
        the same work, and it was judged then."""
        job, present = records.job, records.round
        earlier = await _outcome_of(session, job, job.round - 1)
        if present is None or earlier is None:
            raise Conflict("There is no earlier result to keep.")
        now = self._clock.now()
        present.versions_after = await restore(
            session, self._events, self._blobs, job, job.round - 1, stop, now
        )
        present.status, present.closed_at = RoundStatus.SET_ASIDE, now
        await session.flush()
        records = await load(session, await self._preferences.get(), job.id)
        outcome = Outcome.model_validate(earlier).model_copy(
            update={
                "decided_at": now,
                "sent": _sent(records),
                "disclosures": [*went_back(records), *earlier.disclosures],
            }
        )
        return records, outcome

    async def reconsider(self, job_id: str) -> Outcome | None:
        """Decide a finished job again, because a person waived a check, settled an action or
        edited the result. None when the job is not finished, or was cancelled."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            job = records.job
            if job.status not in FINAL_STATUSES or job.status == JobStatus.CANCELLED:
                return None
            before = await _outcome_of(session, job, job.round)
            ended_by = before.ended_by if before else EndedBy.HANDED_IN
            outcome = await self._judge(session, records, ended_by)
            finished_at = job.finished_at
            await self._write(session, records, outcome, renewed=True)
            job.finished_at = finished_at  # the work ended then, whatever is decided about it now
        return outcome

    async def _judge(
        self,
        session: AsyncSession,
        records: JobRecords,
        ended_by: EndedBy = EndedBy.HANDED_IN,
        *,
        may_quote: bool = True,
    ) -> Outcome:
        planned = planned_checks(self._registry, records)
        seen = await looked(session, records.job)
        headline = records.headline if may_quote else ""
        if not await self._holds(records, planned, headline):
            headline = ""
        return judge(
            records,
            planned,
            at=self._clock.now(),
            seen=seen,
            ended_by=ended_by,
            headline_said=headline,
        )

    async def _holds(
        self, records: JobRecords, planned: Sequence[PlannedCheck], headline: str
    ) -> bool:
        """Whether the agent's own headline may stand over the result: the reviewer found that it
        says the same as the work, and every figure and date in it is there."""
        readers = [each for each in planned if each.checker.key == _READS_THE_HEADLINE]
        if (
            not headline
            or not readers
            or not all(each.status == CheckStatus.PASSED for each in readers)
        ):
            return False
        stored = [each.text_sha256 for each in records.versions.values() if each.text_sha256]
        work = "\n\n".join([await self._blobs.get_text(sha) for sha in stored])
        return await asyncio.to_thread(_is_stated, headline, work)

    async def _write(
        self,
        session: AsyncSession,
        records: JobRecords,
        outcome: Outcome,
        actor: str = "engine",
        *,
        renewed: bool = False,
    ) -> None:
        job = records.job
        values = outcome.model_dump(mode="json", include={"gaps", "guesses", "digest"})
        row = await _outcome_of(session, job, job.round)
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
        row.said, row.shown = outcome.said, outcome.shown
        row.not_tried, row.usual = outcome.not_tried, outcome.usual
        row.digest = values["digest"]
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
        await close_round(
            session, self._events, job, records.limits, outcome.decided_at, renewed=renewed
        )


async def _outcome_of(session: AsyncSession, job: JobRow, number: int) -> OutcomeRow | None:
    return await session.scalar(
        select(OutcomeRow).where(OutcomeRow.job_id == job.id, OutcomeRow.round == number)
    )


async def _keeps_the_earlier(session: AsyncSession, job_id: str) -> CommandRow | None:
    """The instruction to stop this round and keep the result before it. It counts as received
    until the job has ended."""
    return await session.scalar(
        select(CommandRow).where(
            CommandRow.job_id == job_id,
            CommandRow.kind == CommandKind.CANCEL,
            CommandRow.keep == "earlier",
            CommandRow.status == CommandStatus.RECEIVED,
        )
    )


def _is_stated(headline: str, work: str) -> bool:
    known, dated = [*figures(work), *spelled_figures(work)], dates(work)
    return all(
        any(each.agrees(other) and each.unit in ("", other.unit) for other in known)
        for each in figures(headline)
    ) and all(any(each.agrees(other) for other in dated) for each in dates(headline))


def _sent(records: JobRecords) -> list[str]:
    return [each.id for each in records.every_action if each.status == ActionStatus.CONFIRMED]


def judge(
    records: JobRecords,
    planned: list[PlannedCheck],
    *,
    at: datetime,
    seen: Looked = _ALL_SEEN,
    ended_by: EndedBy = EndedBy.HANDED_IN,
    headline_said: str = "",
) -> Outcome:
    """The decision, as a function of the records."""
    stopped = ended_by == EndedBy.CANCELLED
    open_checks = worst_first(
        each
        for each in planned
        if not each.is_closed and not (stopped and each.status in _NOT_MADE)
    )
    matters = open_matters(records, stopped=stopped)
    if stopped:
        status = JobStatus.CANCELLED
    elif planned and not open_checks and not matters and _useful(records, planned):
        status = JobStatus.COMPLETE
    else:
        status = JobStatus.PARTIAL if _useful(records, planned) else JobStatus.BLOCKED
    report = records.report
    is_alone = status == JobStatus.BLOCKED or records.told_above(records.deliverables)
    if status != JobStatus.COMPLETE:
        headline_said = ""  # what is open comes first
    if is_alone and ended_by == EndedBy.HANDED_IN and records.headline and not headline_said:
        # What stood in its way, or what was wrong with a person's file, stands nowhere else.
        report = f"{ended(records.headline)} {report}".strip()
    proved = shown(planned)
    guesses = open_guesses(
        records.clauses, records.questions, records.claims, records.evidence, records.material
    )
    gaps = [*matters, *(gap(each) for each in together(open_checks))]
    waived = len(together(each for each in planned if each.status == CheckStatus.WAIVED))
    return Outcome(
        status=status,
        headline=headline(status, open_checks, matters, gaps, waived, headline_said),
        ended_by=ended_by,
        summary=summary(records, planned, proved),
        gaps=gaps,
        guesses=guesses,
        sent=_sent(records),
        disclosures=disclosures(records, planned, seen, guesses),
        said=handed_in_with(report),
        shown=proved,
        not_tried=not_tried(planned),
        usual=[*usual(planned), *judged_alone(records, planned)],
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
