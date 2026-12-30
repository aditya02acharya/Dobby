"""Finding out afterwards what a call cost, when its answer broke off before saying so."""

from datetime import timedelta

from sqlalchemy import exists, select

from dobby.budget.ledger import Budget
from dobby.budget.prices import read_price
from dobby.contract import CostBasis
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.store.session import Database
from dobby.store.tables import GatewayRow, SpendEntryRow

from .discovery import generation_url
from .failures import RequestFailed
from .gateways import Gateways
from .presets import PRESETS
from .transport import Transport
from .types import Usage

_KEEP_ASKING = timedelta(hours=2)
_MOST_AT_ONCE = 50
_CAN_SAY = [key for key, preset in PRESETS.items() if preset.routes_providers]


class Receipts:
    def __init__(
        self,
        database: Database,
        transport: Transport,
        gateways: Gateways,
        budget: Budget,
        clock: Clock,
    ) -> None:
        self._database = database
        self._transport = transport
        self._gateways = gateways
        self._budget = budget
        self._clock = clock

    async def collect(self) -> int:
        """Replace assumed costs by real ones, where the gateway can say. Call it regularly."""
        unknown = (
            select(SpendEntryRow)
            .where(
                SpendEntryRow.settled,
                SpendEntryRow.basis == CostBasis.UNKNOWN,
                SpendEntryRow.generation_id != "",
                SpendEntryRow.at > self._clock.now() - _KEEP_ASKING,
                exists().where(
                    GatewayRow.preset.in_(_CAN_SAY),
                    SpendEntryRow.model.startswith(GatewayRow.id + "/"),
                ),
            )
            .order_by(SpendEntryRow.at)
            .limit(_MOST_AT_ONCE)
        )
        async with self._database.session() as session:
            entries = (await session.scalars(unknown)).all()
        found = 0
        for entry in entries:
            if usage := await self._ask(entry):
                await self._budget.correct(entry.id, usage)
                found += 1
        return found

    async def _ask(self, entry: SpendEntryRow) -> Usage | None:
        try:
            connection = await self._gateways.connection(entry.model.partition("/")[0])
            url = generation_url(connection, entry.generation_id)
            answer = await self._transport.get(connection, url)
        except RequestFailed, DobbyError:
            return None  # not ready yet, or the gateway is gone
        data = answer.get("data") if isinstance(answer, dict) else None
        cost = read_price(data.get("total_cost")) if isinstance(data, dict) else None
        if not isinstance(data, dict) or cost is None:
            return None
        return Usage(
            input_tokens=data.get("native_tokens_prompt") or data.get("tokens_prompt") or 0,
            output_tokens=data.get("native_tokens_completion")
            or data.get("tokens_completion")
            or 0,
            cached_tokens=data.get("native_tokens_cached") or 0,
            cost_usd=cost,
            reported=True,
            provider=str(data.get("provider_name") or ""),
            generation_id=entry.generation_id,
        )
