"""The completion gate: the only writer of final statuses.

`complete` is computed, never declared. The gate works out for itself which checks the job needs,
what each stored result is worth now, and what else is open. It reads no text an agent wrote.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    CheckStatus,
    CommandKind,
    CommandStatus,
    Digest,
    EndedBy,
    JobStatus,
    Outcome,
    Phase,
    RoundStatus,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict
from dobby.evidence.stated import Material
from dobby.jobs.restoring import restore
from dobby.jobs.snapshots import close_round
from dobby.organisation.preferences import Preferences
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.job_state import move
from dobby.store.session import Database
from dobby.store.tables import CommandRow, OutcomeRow

from .causes import State, causes
from .decided import accept_again
from .disclosures import disclosures, looked, went_back
from .fallback import digest_of, with_told
from .keeping import File, kept, with_versions
from .left_open import LeftOpen
from .matters import open_matters
from .plan import PlannedCheck, planned_checks
from .records import JobRecords, load, outcome_row
from .registry import Registry
from .verdict import outcome_of, sent, status_of
from .words import worst_first

_WAITS = frozenset({JobStatus.WAITING, JobStatus.PAUSED})
_WRONG = frozenset({State.FAILED, State.LEFT, State.TWO_READINGS, State.THEIRS})
_NOT_MADE = frozenset({CheckStatus.NOT_RUN, CheckStatus.STALE})
_READS_THE_HEADLINE = "reader_review"


@dataclass(frozen=True)
class Made:
    """A digest, and the hash of the records it was made from."""

    digest: Digest
    basis: str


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
        """What the gate would decide now. Writes nothing. What is open is only asked while the job
        waits for somebody: as long as it works, Dobby may still settle it."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id)
            planned = planned_checks(self._registry, records)
            left = await self._left(session, records, planned, EndedBy.HANDED_IN, may_quote=False)
        outcome = outcome_of(left, planned, self._clock.now())
        if records.job.status in _WAITS:
            outcome.digest = digest_of(left)
        return outcome

    async def read_digest(self, job_id: str) -> Digest:
        """For a job that ended before there were digests, from what is stored about it. Writes
        nothing, and the job keeps the status it got."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id)
            stored = await outcome_row(session, records.job, records.job.round)
            planned = planned_checks(self._registry, records)
            ended_by = stored.ended_by if stored else EndedBy.HANDED_IN
            left = await self._left(session, records, planned, ended_by)
        digest = digest_of(replace(left, status=records.job.status))
        if records.job.status == JobStatus.COMPLETE:
            digest.asks, digest.still_to_do = [], []
        return digest

    async def left_open(self, job_id: str, ended_by: EndedBy) -> LeftOpen:
        """What there is to write a digest from, if the job ends now. Writes nothing."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id)
            session.expunge_all()  # what is accepted again here is written by `decide`
            planned = planned_checks(self._registry, records)
            accept_again(planned)
            return await self._left(session, records, planned, ended_by)

    async def decide(
        self,
        job_id: str,
        *,
        epoch: int | None = None,
        ended_by: EndedBy = EndedBy.HANDED_IN,
        made: Made | None = None,
    ) -> Outcome:
        """Decide, record the outcome of this round and finish the job.

        `ended_by` says why the work stopped, which only the engine knows. `epoch` is the caller's
        claim on the job; a worker that lost its lease gets `Conflict`. Read the inbox first: an
        instruction that was not applied is a gap. `made` is a digest that a model had a part in; it
        counts only if nothing has changed since.
        """
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            if epoch is not None and records.job.epoch != epoch:
                raise Conflict("Another worker has taken over this job.")
            # Somebody may have said so while the last checks were made.
            if stop := await _keeps_the_earlier(session, job_id):
                records, outcome, basis = await self._back(session, records, stop)
            else:
                planned = planned_checks(self._registry, records)
                for each in accept_again(planned):
                    await self._events.append(session, job_id, "check.finished", each, "engine")
                left = await self._left(session, records, planned, ended_by)
                outcome, basis = outcome_of(left, planned, self._clock.now()), left.basis
                is_of_this = made is not None and made.basis == basis
                outcome.digest = made.digest if made and is_of_this else digest_of(left)
            await self._write(session, records, outcome, basis)
        return outcome

    async def cancel(self, job_id: str, *, by: str) -> Outcome:
        """Finish as cancelled, saying what cannot be undone and what may still cost money. When
        the person wants to keep the result of the round before, that one stands again."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            if stop := await _keeps_the_earlier(session, job_id):
                records, outcome, basis = await self._back(session, records, stop)
            else:
                planned = planned_checks(self._registry, records)
                left = await self._left(session, records, planned, EndedBy.CANCELLED)
                outcome, basis = outcome_of(left, planned, self._clock.now()), left.basis
            await self._write(session, records, outcome, basis, by)
        return outcome

    async def _back(
        self, session: AsyncSession, records: JobRecords, stop: CommandRow
    ) -> tuple[JobRecords, Outcome, str]:
        """Everything as the round before ended, with its outcome. Nothing is judged anew: it is
        the same work, and it was judged then."""
        job, present = records.job, records.round
        earlier = await outcome_row(session, job, job.round - 1)
        if present is None or earlier is None:
            raise Conflict("There is no earlier result to keep.")
        now = self._clock.now()
        present.versions_after = await restore(
            session, self._events, self._blobs, job, job.round - 1, stop, now
        )
        present.status, present.closed_at = RoundStatus.SET_ASIDE, now
        await session.flush()
        records = await load(session, await self._preferences.get(), job.id)
        outcome, told = Outcome.model_validate(earlier), went_back(records)
        digest = with_versions(outcome.digest, present.versions_after)
        if earlier.digest_basis:
            digest = with_told(digest, told)
        outcome = outcome.model_copy(
            update={
                "decided_at": now,
                "sent": sent(records),
                "disclosures": [*(each.text for each in told), *earlier.disclosures],
                "digest": digest,
            }
        )
        return records, outcome, earlier.digest_basis

    async def reconsider(self, job_id: str) -> Outcome | None:
        """Decide a finished job again, because a person waived a check, settled an action or
        edited the result. None when the job is not finished, or was cancelled."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            records = await load(session, settings, job_id, lock=True)
            job = records.job
            if job.status not in FINAL_STATUSES or job.status == JobStatus.CANCELLED:
                return None
            before = await outcome_row(session, job, job.round)
            planned = planned_checks(self._registry, records)
            ended_by = before.ended_by if before else EndedBy.HANDED_IN
            left = await self._left(session, records, planned, ended_by)
            outcome = outcome_of(left, planned, self._clock.now())
            stored = Digest.model_validate(before.digest) if before else Digest()
            if before and before.digest_basis:
                outcome.digest = kept(stored, left, await self._changed(records))
            else:
                outcome.digest = digest_of(left)
            finished_at = job.finished_at
            await self._write(session, records, outcome, left.basis, renewed=True)
            job.finished_at = finished_at  # the work ended then, whatever is decided about it now
        return outcome

    async def _changed(self, records: JobRecords) -> dict[str, File]:
        """The files that a person changed since the round was last decided about."""
        then = records.round.versions_after if records.round else {}
        return {
            id_: File(row.number, await self._blobs.get_text(row.text_sha256))
            if row.text_sha256
            else File(row.number, "")
            for id_, row in records.versions.items()
            if then.get(id_) != row.number
        }

    async def _left(
        self,
        session: AsyncSession,
        records: JobRecords,
        planned: Sequence[PlannedCheck],
        ended_by: EndedBy,
        *,
        may_quote: bool = True,
    ) -> LeftOpen:
        """Everything the outcome is made from."""
        stopped = ended_by == EndedBy.CANCELLED
        open_checks = worst_first(
            each
            for each in planned
            if not each.is_closed and not (stopped and each.status in _NOT_MADE)
        )
        found = causes(open_checks)
        matters = open_matters(records, stopped=stopped)
        left = LeftOpen(
            records,
            status_of(records, planned, found, matters, stopped=stopped),
            ended_by,
            found,
            matters,
            disclosures(records, list(planned), await looked(session, records.job)),
        )
        says_it = may_quote and await self._holds(left, planned)
        return replace(left, headline=records.headline) if says_it else left

    async def _holds(self, left: LeftOpen, planned: Sequence[PlannedCheck]) -> bool:
        """Whether the agent's own headline may stand over the result: nothing is wrong with the
        work, the reviewer found that it says the same, and every figure and date in it is there."""
        records = left.records
        readers = [each for each in planned if each.checker.key == _READS_THE_HEADLINE]
        if (
            not records.headline
            or not readers
            or not all(each.status == CheckStatus.PASSED for each in readers)
            or any(each.state in _WRONG for each in left.causes)
        ):
            return False
        stored = [each.text_sha256 for each in records.versions.values() if each.text_sha256]
        work = "\n\n".join([await self._blobs.get_text(sha) for sha in stored])
        return await asyncio.to_thread(Material(work).states, records.headline)

    async def _write(
        self,
        session: AsyncSession,
        records: JobRecords,
        outcome: Outcome,
        basis: str,
        actor: str = "engine",
        *,
        renewed: bool = False,
    ) -> None:
        job = records.job
        values = outcome.model_dump(mode="json", include={"gaps", "guesses", "digest"})
        row = await outcome_row(session, job, job.round)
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
        row.digest, row.digest_basis = values["digest"], basis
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
