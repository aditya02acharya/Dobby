"""Finding out whether a sentence helps, before everybody's jobs go by it.

The worker does the same unfamiliar tasks with and without it. Both sides get the same model,
material and room to answer, and code grades them. A few tasks can only show a large effect, so
"insufficient evidence" is the usual and honest result. A trial decides nothing: an owner does.
"""

import asyncio
import logging
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.core.clock import Clock
from dobby.core.errors import Conflict, DobbyError, Invalid
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import KeptRow, TrialRow

from .comparison import Comparison, Pair, Tally
from .tasks import Task, unfamiliar

logger = logging.getLogger(__name__)

TASKS = 12
# The worker that runs a trial says so again and again. After a crash the next worker carries on
# when this has passed, and not an hour later.
_LEASE = timedelta(minutes=2)
_RENEW_EVERY = 30.0  # seconds
_CHANGED = "It was changed, forgotten or taken back while it was being tried."


async def begin_trial(session: AsyncSession, row: KeptRow, model: str | None, at: datetime) -> None:
    """Queue a trial of these words, unless one is under way or done. The worker runs it.

    When no task fits, that is the result, and nothing is spent on finding it out."""
    earlier = await _trials_of(session, row.id)
    if any(_is_of(trial, row) and trial.status in ("running", "done") for trial in earlier):
        return
    fitting = pick(row.kinds, unfamiliar(()))
    tasks = pick(row.kinds, unfamiliar(_met_by_other_words(earlier, row)))[:TASKS]
    if tasks and model is None:
        raise Invalid("Choose the usual model under Setup, Models first: the trial needs one.")
    trial = TrialRow(
        subject=row.id,
        candidate=row.text,
        kinds=row.kinds,
        model=(model or "") if tasks else "",
        planned=len(tasks),
        at=at,
    )
    if not tasks:
        trial.status, trial.finished_at = "done", at
        trial.conclusion = Tally(0, 0, 0).conclusion
        trial.explanation = (
            "Dobby has no tasks for this kind of work, so it was not tried."
            if not fitting
            else "Earlier wordings have met every task for this kind of work, so none is left "
            "that could show something new."
        )
    session.add(trial)


async def was_tried(session: AsyncSession, row: KeptRow) -> bool:
    trials = await _trials_of(session, row.id)
    return any(_is_of(trial, row) and trial.status == "done" for trial in trials)


async def latest_trials(session: AsyncSession, rows: Collection[KeptRow]) -> dict[str, TrialRow]:
    """Of each, by its id. A trial says nothing about words that were changed after it."""
    by_id = {row.id: row for row in rows}
    query = select(TrialRow).where(TrialRow.subject.in_(by_id)).order_by(TrialRow.at, TrialRow.id)
    return {
        trial.subject: trial
        for trial in await session.scalars(query)
        if _is_of(trial, by_id[trial.subject])
    }


class Trials:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        comparison: Comparison,
        *,
        renew_every: float = _RENEW_EVERY,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._comparison = comparison
        self._renew_every = renew_every

    async def run_due(self) -> bool:
        """Run one waiting trial, or carry on with one whose worker died. For the worker."""
        trial_id = await self._claim()
        if trial_id is None:
            return False
        holding = asyncio.create_task(self._hold(trial_id))
        try:
            await self._run(trial_id)
        except asyncio.CancelledError:
            await self._release(trial_id)  # the next worker carries on without waiting an hour
            raise
        except DobbyError as problem:
            logger.warning("Trial %s stopped: %s", trial_id, problem)
            await self._finish(trial_id, failed=f"It could not be finished. {problem.message}")
        finally:
            holding.cancel()
            await asyncio.gather(holding, return_exceptions=True)
        return True

    async def _hold(self, trial_id: str) -> None:
        """Keep the trial ours for as long as this worker lives, however long one call takes."""
        while True:
            await asyncio.sleep(self._renew_every)
            async with self._database.session() as session:
                await session.execute(
                    update(TrialRow)
                    .where(TrialRow.id == trial_id, TrialRow.status == "running")
                    .values(lease_until=self._clock.now() + _LEASE)
                )

    async def _run(self, trial_id: str) -> None:
        async with self._database.session() as session:
            trial = await session.get(TrialRow, trial_id)
            if trial is None:
                return
            await _require_wanted(session, trial)
            met = _met_by_other_words(await _trials_of(session, trial.subject), trial)
        done = _tasks_of([trial])
        tasks = pick(trial.kinds, unfamiliar(met))[: trial.planned]
        left = [task for task in tasks if task.id not in done]
        async for pair in self._comparison.run(trial.model, trial.candidate, left, trial_id):
            await self._keep(trial_id, pair)
        await self._finish(trial_id)

    async def _claim(self) -> str | None:
        now = self._clock.now()
        due = (
            select(TrialRow.id)
            .where(
                TrialRow.status == "running",
                or_(TrialRow.lease_until.is_(None), TrialRow.lease_until < now),
            )
            .order_by(TrialRow.at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        async with self._database.session() as session:
            return await session.scalar(
                update(TrialRow)
                .where(TrialRow.id == due.scalar_subquery())
                .values(lease_until=now + _LEASE)
                .returning(TrialRow.id)
            )

    async def _release(self, trial_id: str) -> None:
        async with self._database.session() as session:
            await session.execute(
                update(TrialRow).where(TrialRow.id == trial_id).values(lease_until=None)
            )

    async def _keep(self, trial_id: str, pair: Pair) -> None:
        async with self._database.session() as session:
            trial = await session.get(TrialRow, trial_id, with_for_update=True)
            if trial is None:
                raise Conflict(_CHANGED)
            await _require_wanted(session, trial)
            if trial.status != "running" or pair.task in _tasks_of([trial]):
                return  # another worker was faster
            trial.results = [*trial.results, pair.as_json()]
            tally = Tally.of([Pair(**result) for result in trial.results])
            trial.cases = len(trial.results)
            trial.better, trial.worse, trial.same = tally.better, tally.worse, tally.same
            trial.lease_until = self._clock.now() + _LEASE

    async def _finish(self, trial_id: str, failed: str = "") -> None:
        baseline, candidate, unknown = await self._comparison.cost(trial_id)
        async with self._database.session() as session:
            trial = await session.get(TrialRow, trial_id, with_for_update=True)
            if trial is None or trial.status != "running":
                return
            pairs = [Pair(**result) for result in trial.results]
            trial.baseline_cost_usd, trial.candidate_cost_usd = baseline, candidate
            trial.status = "failed" if failed else "done"
            trial.conclusion = "" if failed else Tally.of(pairs).conclusion
            trial.explanation = failed or explain(pairs, unknown)
            trial.finished_at = self._clock.now()
            await self._events.append(
                session, None, "kept.changed", {"id": trial.subject, "trial": trial.status}
            )


def pick(kinds: Collection[str], tasks: Sequence[Task]) -> list[Task]:
    """Those of the kind of work it is for. For any kind, all."""
    return [task for task in tasks if not kinds or task.kind in kinds]


def explain(pairs: Sequence[Pair], unknown_costs: int) -> str:
    """The result in words, with what it cannot show."""
    tally = Tally.of(pairs)
    parts = [f"Of {len(pairs)} tasks, {tally.better} went better and {tally.worse} went worse."]
    if tally.conclusion == "insufficient evidence":
        if all(pair.baseline == 1 for pair in pairs):
            parts.append("The model did all of them right without it, so they could not show more.")
        elif tally.better + tally.worse == 0:
            parts.append("It made no difference to these tasks.")
        else:
            parts.append("That could easily be chance.")
    if tally.worse:
        worst = next(pair for pair in pairs if pair.candidate < pair.baseline)
        parts.append(f"What went wrong with it: {worst.candidate_note}")
    if unknown_costs:
        parts.append(f"The cost of {unknown_costs} calls is not known and not included.")
    return " ".join(parts)


async def _require_wanted(session: AsyncSession, trial: TrialRow) -> None:
    """Money is spent only for as long as the answer is of use to somebody."""
    row = await session.get(KeptRow, trial.subject)
    if row is None or not row.offered or not _is_of(trial, row):
        raise Conflict(_CHANGED)


async def _trials_of(session: AsyncSession, subject: str) -> Sequence[TrialRow]:
    return (await session.scalars(select(TrialRow).where(TrialRow.subject == subject))).all()


def _is_of(trial: TrialRow, row: KeptRow) -> bool:
    return trial.candidate == row.text and set(trial.kinds) == set(row.kinds)


def _met_by_other_words(trials: Sequence[TrialRow], now: KeptRow | TrialRow) -> set[str]:
    """Whoever words it anew may have seen how these tasks went, so they prove nothing about it."""
    text = now.text if isinstance(now, KeptRow) else now.candidate
    return _tasks_of([trial for trial in trials if trial.candidate != text])


def _tasks_of(trials: Sequence[TrialRow]) -> set[str]:
    return {result["task"] for trial in trials for result in trial.results}
