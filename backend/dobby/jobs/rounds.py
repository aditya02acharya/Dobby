"""Opening another round of a job that has ended.

Everything found so far stays. Money and working time are counted anew, a deadline that has passed
ends with its round, and what else a person limited holds for good. `snapshots` keeps what a round
ended with, and `history` reads the rounds.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.policy import Policy
from dobby.budget.rounds import open_round
from dobby.contract import (
    CommandCreate,
    Limits,
    Person,
    Phase,
    RoundStatus,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid
from dobby.deliverables.present import present
from dobby.organisation.access import Authority, require_job
from dobby.organisation.preferences import Preferences
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import CommandRow, JobRow, RoundRow
from dobby.store.tables.jobs import RULES_VERSION

from .accepted import accept_no_longer, remember_accepted
from .agreement import take_back_lines
from .limits import require_allowed
from .models import ModelChoices
from .restoring import restore
from .snapshots import closing_event, keep_state, round_of
from .state import elapsed, is_final
from .terms import apply_limits, apply_models


@dataclass(frozen=True)
class RoundTerms:
    """What a person sets for the new round, known to be possible. Empty: as before."""

    limits: Limits | None = None  # only the fields that change
    model: str | None = None
    review_model: str | None = None
    meaning: Sequence[str] = ()  # of the other model, in sentences


class Rounds:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        blobs: Blobs,
        preferences: Preferences,
        policy: Policy,
        models: ModelChoices,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._blobs = blobs
        self._preferences = preferences
        self._policy = policy
        self._models = models

    async def vet(self, job_id: str, wanted: CommandCreate, person: Person) -> RoundTerms:
        """Refuse now, in words, what would only fail later. Comes before the transaction."""
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE)
            if not is_final(job):
                refuse_terms(wanted)  # it may end before the transaction, and would forget them
                return RoundTerms()
            if wanted.from_round is not None:
                await _require_kept(session, job, wanted.from_round)
        settings = await self._preferences.get()
        limits: Limits = await self._policy.effective(job_id)
        if wanted.limits:
            require_allowed(wanted.limits, settings.organisation, self._clock.now())
            if "allowed_models" in wanted.limits.model_fields_set:
                allowed = {"allowed_models": wanted.limits.allowed_models}
                limits = limits.model_copy(update=allowed)
                if allowed["allowed_models"] and not wanted.model:
                    await self._models.require_usable(job.model, settings, limits)
        for ref in filter(None, (wanted.model, wanted.review_model)):
            await self._models.require_usable(ref, settings, limits)
        meaning = []
        if wanted.model and wanted.model != job.model:
            meaning = await self._models.differences(job.model, wanted.model)
        return RoundTerms(wanted.limits, wanted.model, wanted.review_model, meaning)

    async def open(
        self,
        session: AsyncSession,
        job: JobRow,
        command: CommandRow,
        terms: RoundTerms,
        *,
        from_round: int | None = None,
    ) -> RoundRow:
        """Begin the next round, in the caller's transaction, which holds the lock on `job`.

        `command` opens it. The caller moves the job to its next status.
        """
        now = self._clock.now()
        before = await round_of(session, job)
        await keep_state(session, job, before)  # with what people changed since it ended
        await self._follow_withdrawals(session, job, before, now)
        if from_round is None:
            versions = {each.id: each.current_version for each in await present(session, job.id)}
        else:
            versions = await restore(
                session, self._events, self._blobs, job, from_round, command, now
            )
        _reset(job, now)
        await open_round(session, job.id, now)
        row = RoundRow(
            job_id=job.id,
            number=job.round,
            command_id=command.id,
            from_round=from_round,
            by=command.by,
            opened_at=now,
            model=terms.model or job.model,
            review_model=terms.review_model or job.review_model,
            first_step=job.step + 1,
            versions_before=versions,
        )
        session.add(row)
        command.round = job.round
        data = {"number": job.round, "command_id": command.id}
        await self._events.append(session, job.id, "round.opened", data, command.by)
        if terms.limits:
            await apply_limits(session, self._events, job, terms.limits, command.by, now)
        await apply_models(
            session,
            self._events,
            job,
            terms.model,
            terms.review_model,
            terms.meaning,
            command.by,
            now,
        )
        await remember_accepted(session, job.id, from_round or before.number)
        if command.clause_id:
            await accept_no_longer(session, [command.clause_id])
        return row

    async def _follow_withdrawals(
        self, session: AsyncSession, job: JobRow, ended: RoundRow, now: datetime
    ) -> None:
        """What was taken back since the round ended left its result as it was. Now it counts.
        Counted from its beginning: a check that was made again has ended it once more."""
        rows = await session.scalars(
            select(CommandRow).where(
                CommandRow.job_id == job.id, CommandRow.withdrawn_at >= ended.opened_at
            )
        )
        taken_back = rows.all()
        if taken_back:
            ids = [each.id for each in taken_back]
            by = taken_back[-1].withdrawn_by or job.requested_by
            await take_back_lines(session, self._events, job, ids, by, now)

    async def set_aside(self, session: AsyncSession, job: JobRow) -> None:
        """This round is being stopped, and the result before it stays. `Gate.cancel` puts it back:
        until then the row says so."""
        if job.round == 1:
            raise Invalid("There is no earlier result to keep. Stop the job, or let it finish.")
        await _require_kept(session, job, job.round - 1)
        row = await round_of(session, job)
        row.status, row.closed_at = RoundStatus.SET_ASIDE, None


def refuse_terms(wanted: CommandCreate) -> None:
    """While a round is under way, nothing of what only a new one can have."""
    if wanted.limits or wanted.model or wanted.review_model or wanted.from_round is not None:
        raise Conflict(
            "This round is still under way. Change its limits below, or wait until it has ended."
        )


def _reset(job: JobRow, now: datetime) -> None:
    job.round += 1
    job.phase = Phase.WORK
    job.rules_version = RULES_VERSION
    job.repairs = job.failures = job.outages = 0
    job.trouble_since = None
    job.stall = None
    job.stall_level = job.stall_step = 0
    job.progress_step = job.step
    job.closing_steps = None
    job.headline = ""
    job.unlikely_to_fit = None
    job.round_worked_from, _ = elapsed(job, now)
    job.limits = {
        name: value for name, value in job.limits.items() if not _is_over(name, value, now)
    }
    job.brief_limits = [
        each for each in job.brief_limits if not _is_over(each["field"], each["value"], now)
    ]


def _is_over(field: str, value: object, now: datetime) -> bool:
    if field != "deadline_at" or value is None:
        return False
    deadline = Limits.model_validate({field: value}).deadline_at
    return deadline is not None and deadline <= now


async def _require_kept(session: AsyncSession, job: JobRow, number: int) -> None:
    if not 1 <= number <= job.round:
        raise Invalid(f"This job has no round {number}.")
    if number == job.round:
        raise Invalid(f"Round {number} is what there is now. Say what should change.")
    if await closing_event(session, job.id, number) is None:
        raise Conflict(
            f"What round {number} ended with was not kept, so nobody can go back to it. Open it "
            "and say what you want from it."
        )
