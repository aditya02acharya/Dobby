"""Finding out whether a lesson helps, before anybody relies on it.

The worker does the same unfamiliar tasks with and without the lesson. Both sides get the same
model, material and room to answer, and code grades them. A few tasks can only show a large effect,
so "insufficient evidence" is the usual and honest result. A trial never changes the lesson: a
person decides.
"""

import asyncio
import logging
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Memory, MemoryKind, Person
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, DobbyError, Invalid, NotFound
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import MemoryRow, TrialRow

from .comparison import Comparison, Pair, Tally
from .memories import Memories
from .recall import match
from .tasks import Task, unfamiliar

logger = logging.getLogger(__name__)

TASKS = 12
# The worker that runs a trial says so again and again. After a crash the next worker carries on
# when this has passed, and not an hour later.
_LEASE = timedelta(minutes=2)
_RENEW_EVERY = 30.0  # seconds


class Trials:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        memories: Memories,
        comparison: Comparison,
        *,
        renew_every: float = _RENEW_EVERY,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._memories = memories
        self._comparison = comparison
        self._renew_every = renew_every

    async def start(self, memory_id: str, person: Person) -> Memory:
        """Queue a trial. The worker runs it and the memory shows how it goes."""
        memory = await self._memories.get(memory_id, person)
        if memory.kind == MemoryKind.PERSONAL:
            raise Invalid("A personal fact cannot be tried. Correct it if it is wrong.")
        model = (await self._preferences.get()).default_model
        if model is None:
            raise Invalid("Choose a default model under Setup first: a trial needs one.")
        async with self._database.session() as session:
            row = await session.get(MemoryRow, memory_id, with_for_update=True)
            if row is None:
                raise NotFound("There is no such memory.")
            trials = await self._trials_of(session, memory_id)
            if any(trial.status == "running" for trial in trials):
                raise Conflict("This is being tried already.")
            if len(unfamiliar(_tasks_seen(trials))) < TASKS:
                raise Conflict(
                    "It has met every task by now, and a task that is not new to it proves nothing."
                )
            session.add(
                TrialRow(
                    subject=memory_id,
                    candidate=row.text,
                    model=model,
                    planned=TASKS,
                    at=self._clock.now(),
                )
            )
            await self._events.append(
                session, None, "memory.changed", {"id": memory_id, "trial": "running"}, person.name
            )
        return await self._memories.get(memory_id, person)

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
            memory = await session.get(MemoryRow, trial.subject)
            before = await self._trials_of(session, trial.subject)
        if memory is None or memory.text != trial.candidate:
            await self._finish(trial_id, failed="The lesson was changed while it was being tried.")
            return
        done = _tasks_seen([trial])
        seen = _tasks_seen([other for other in before if other.id != trial_id])
        tasks = [task for task in pick(memory, unfamiliar(seen)) if task.id not in done]
        async for pair in self._comparison.run(trial.model, f"- {memory.text}", tasks, trial_id):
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
                raise Conflict("The lesson was deleted while it was being tried.")
            if trial.status != "running" or pair.task in _tasks_seen([trial]):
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
                session, None, "memory.changed", {"id": trial.subject, "trial": trial.status}
            )

    async def _trials_of(self, session: AsyncSession, subject: str) -> Sequence[TrialRow]:
        return (await session.scalars(select(TrialRow).where(TrialRow.subject == subject))).all()


def pick(memory: MemoryRow, tasks: Sequence[Task]) -> list[Task]:
    """Tasks the lesson claims to apply to come first. The rest show whether it does harm."""
    return sorted(tasks, key=lambda task: match(memory, task.request, [task.kind]) is None)[:TASKS]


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


def _tasks_seen(trials: Sequence[TrialRow]) -> set[str]:
    return {result["task"] for trial in trials for result in trial.results}
