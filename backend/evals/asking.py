"""Asking one model the questions of a suite, through the same gateway client as the product."""

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select

from dobby.contract import CostBasis, ModelInfo, SpendPurpose
from dobby.core.errors import DobbyError, NotFound
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.types import ModelCall
from dobby.services import Services
from dobby.store.tables import SpendEntryRow

from .suites import Question


class CapReached(DobbyError):
    """The money set aside for this run is used up. Nothing more was sent."""

    code = "cap_reached"


@dataclass(frozen=True)
class Cost:
    usd: Decimal = Decimal(0)
    unknown_calls: int = 0  # calls whose cost nobody reported; they are not in `usd`

    def __str__(self) -> str:
        unknown = f", and {self.unknown_calls} calls of unknown cost" if self.unknown_calls else ""
        return f"${self.usd:.4f}{unknown}"


class Answerer:
    """Stops asking when the run has cost `most_usd`. Calls under way may exceed it slightly."""

    def __init__(
        self, services: Services, model: str, run_id: str, *, most_usd: Decimal, parallel: int = 4
    ) -> None:
        self.model = model
        self.run_id = run_id
        self._services = services
        self._most = most_usd
        self._places = asyncio.Semaphore(parallel)

    async def ask[T: BaseModel](self, question: Question, schema: type[T], *, side: str) -> T:
        """Raises InvalidAnswer when the model gives nothing usable."""
        async with self._places:
            call = await self._call(question, side)
            return await self._services.model_client.structured(call, schema)

    async def write(self, question: Question, *, side: str) -> str:
        async with self._places:
            turn = await self._services.model_client.complete(await self._call(question, side))
        if not turn.text.strip():
            raise InvalidAnswer("The model gave no text.", reason=turn.finish)
        return turn.text

    async def cost(self, side: str = "") -> Cost:
        """Of one side of a comparison, or of everything this run has asked."""
        entry = SpendEntryRow
        mine = (
            entry.run_id == f"{self.run_id}:{side}"
            if side
            else entry.run_id.startswith(f"{self.run_id}:", autoescape=True)
        )
        query = select(
            func.coalesce(func.sum(entry.actual_usd), 0),
            func.count().filter(entry.settled, entry.basis == CostBasis.UNKNOWN),
        ).where(mine)
        async with self._services.database.session() as session:
            usd, unknown = (await session.execute(query)).one()
        return Cost(Decimal(usd), unknown)

    async def require_money(self) -> None:
        """Raises CapReached when this run may ask nothing more."""
        if (spent := (await self.cost()).usd) >= self._most:
            raise CapReached(
                f"This run has cost ${spent:.2f} and may cost ${self._most:.2f}. "
                "Allow more with --max-usd."
            )

    async def _call(self, question: Question, side: str) -> ModelCall:
        await self.require_money()
        return ModelCall(
            model_ref=self.model,
            system=question.system,
            messages=[{"role": "user", "content": _content(question)}],
            purpose=SpendPurpose.LEARNING,
            run_id=f"{self.run_id}:{side}",
            prompts=(),
        )


def _content(question: Question) -> str | list[dict[str, Any]]:
    """Pictures go beside the words, as the product sends them."""
    if not question.pictures:
        return question.user
    shown = [{"type": "image_url", "image_url": {"url": url}} for url in question.pictures]
    return [{"type": "text", "text": question.user}, *shown]


async def find_model(services: Services, wanted: str) -> ModelInfo:
    """A model by its reference, by "gateway name/model id", or by its id if only one has it."""
    models = await services.models.find()
    for name in (
        lambda model: model.ref,
        lambda model: f"{model.gateway_name}/{model.model_id}".casefold(),
        lambda model: model.model_id,
    ):
        found = [model for model in models if name(model) in (wanted, wanted.casefold())]
        if len(found) == 1:
            return found[0]
    listed = ", ".join(f"{model.gateway_name}/{model.model_id}" for model in models[:12]) or "none"
    raise NotFound(f"No single model is called {wanted}. Some that are offered: {listed}.")
