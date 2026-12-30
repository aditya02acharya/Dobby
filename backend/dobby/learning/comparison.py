"""The same tasks done twice under equal conditions, with and without a piece of advice."""

import asyncio
from collections.abc import AsyncIterator, Coroutine, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from dobby.contract import CostBasis, SpendPurpose
from dobby.gateway.client import ModelClient
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import Prompts
from dobby.store.session import Database
from dobby.store.tables import SpendEntryRow

from .statistics import sign_test
from .tasks import Task

OUTPUT_TOKENS = 1_500  # for either side, so that neither can win by writing more
SURE = 0.05


@dataclass(frozen=True)
class Pair:
    """How one task went on both sides."""

    task: str
    baseline: float
    candidate: float
    baseline_note: str = ""
    candidate_note: str = ""

    def as_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Tally:
    better: int
    worse: int
    same: int

    @classmethod
    def of(cls, pairs: Sequence[Pair]) -> Tally:
        better = sum(pair.candidate > pair.baseline for pair in pairs)
        worse = sum(pair.candidate < pair.baseline for pair in pairs)
        return cls(better, worse, len(pairs) - better - worse)

    @property
    def conclusion(self) -> str:
        if sign_test(self.better, self.worse) <= SURE:
            return "better"
        if sign_test(self.worse, self.better) <= SURE:
            return "worse"
        return "insufficient evidence"


async def _both[T](one: Coroutine[Any, Any, T], other: Coroutine[Any, Any, T]) -> tuple[T, T]:
    """Both at once. When one fails, the other is stopped, because it would only cost money."""
    tasks = asyncio.create_task(one), asyncio.create_task(other)
    try:
        return await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class Comparison:
    def __init__(self, database: Database, prompts: Prompts, models: ModelClient) -> None:
        self._database = database
        self._prompts = prompts
        self._models = models

    async def run(
        self, model: str, advice: str, tasks: Sequence[Task], run_id: str
    ) -> AsyncIterator[Pair]:
        """One pair at a time, so that a caller can store each and carry on after a crash."""
        for task in tasks:
            baseline, candidate = await _both(
                self._do(model, task, "", f"{run_id}:baseline"),
                self._do(model, task, advice, f"{run_id}:candidate"),
            )
            yield Pair(task.id, baseline[0], candidate[0], baseline[1], candidate[1])

    async def cost(self, run_id: str) -> tuple[Decimal, Decimal, int]:
        """What each side cost, and how many calls have a cost that nobody reported."""
        baseline, unknown = await self._cost_of(f"{run_id}:baseline")
        candidate, unknown_too = await self._cost_of(f"{run_id}:candidate")
        return baseline, candidate, unknown + unknown_too

    async def _do(self, model: str, task: Task, lessons: str, run_id: str) -> tuple[float, str]:
        advice = self._prompts.render("advice", lessons=lessons).text if lessons else ""
        prompt = self._prompts.render(
            "work_sample", model=model, request=task.request, material=task.material, advice=advice
        )
        call = ModelCall(
            model_ref=model,
            system=prompt.text,
            messages=prompt.messages(),
            purpose=SpendPurpose.LEARNING,
            run_id=run_id,
            max_output=OUTPUT_TOKENS,
        )
        turn = await self._models.complete(call)
        return task.grade(turn.text)

    async def _cost_of(self, run_id: str) -> tuple[Decimal, int]:
        entry = SpendEntryRow
        query = select(
            func.coalesce(func.sum(entry.actual_usd), 0),
            func.count().filter(entry.basis == CostBasis.UNKNOWN),
        ).where(entry.run_id == run_id)
        async with self._database.session() as session:
            total, unknown = (await session.execute(query)).one()
        return Decimal(total), unknown
