"""Money for one request: set aside before it is sent, and settled whatever happens to it."""

import asyncio
from collections.abc import Coroutine
from dataclasses import replace
from decimal import Decimal
from typing import Any

from dobby.budget.errors import BudgetExceeded
from dobby.budget.ledger import Budget, Estimate, Reservation
from dobby.budget.prices import Prices
from dobby.core.clock import Clock

from .answer import Answer
from .plan import LEAST_OUTPUT
from .tokens import most_tokens
from .types import ModelCall

_PAUSE = 2.0
_LONGEST_WAIT = 120.0  # for other calls to be settled, which is about as long as one takes


class Payments:
    def __init__(self, budget: Budget, clock: Clock) -> None:
        self._budget = budget
        self._clock = clock

    async def reserve(
        self, call: ModelCall, size: int, output: int, prices: Prices | None, *, retry: bool
    ) -> tuple[int, Reservation]:
        """Set money aside for a request of about `size` tokens.

        Returns how many tokens the answer may have: at most `output`, and fewer when the money
        does not suffice. Raises BudgetExceeded when it does not suffice for a useful answer.
        """
        give_up_at = self._clock.monotonic() + _LONGEST_WAIT
        while True:
            estimate = Estimate(most_tokens(size), output, prices)
            try:
                return output, await self._reserve(call, estimate, retry=retry)
            except BudgetExceeded as error:
                if error.may_pass and self._clock.monotonic() < give_up_at:
                    await self._clock.sleep(_PAUSE)
                elif output <= LEAST_OUTPUT:
                    raise
                else:
                    output = max(output // 2, LEAST_OUTPUT)

    async def settle(
        self,
        reservation: Reservation,
        answer: Answer,
        in_header: Decimal | None,
        *,
        cost_nothing: bool,
    ) -> None:
        """Enter what was used, also in `answer`. Finishes even when the call is cancelled."""
        if cost_nothing and not answer.usage.reported:
            await _to_the_end(self._budget.release(reservation))
            return
        cost = answer.usage.cost_usd
        if cost is None:
            cost = in_header or None  # LiteLLM says zero there when it does not know
        answer.usage = replace(
            answer.usage,
            cost_usd=cost,
            provider=answer.provider,
            generation_id=answer.generation_id,
        )
        await _to_the_end(self._budget.settle(reservation, answer.usage))

    async def _reserve(self, call: ModelCall, estimate: Estimate, *, retry: bool) -> Reservation:
        reserving = asyncio.create_task(self._budget.reserve(call, estimate, retry=retry))
        try:
            return await asyncio.shield(reserving)
        except asyncio.CancelledError:
            await _to_the_end(self._undo(reserving))
            raise

    async def _undo(self, reserving: asyncio.Task[Reservation]) -> None:
        try:
            reservation = await reserving
        except Exception:  # noqa: BLE001 - whatever it was, nothing is reserved
            return
        await self._budget.release(reservation)


async def _to_the_end(work: Coroutine[Any, Any, None]) -> None:
    """Finish the bookkeeping even when the job is being stopped, and only then let go."""
    task = asyncio.ensure_future(work)
    cancelled: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as error:
            if task.cancelled():
                raise
            cancelled = error
    task.result()
    if cancelled:
        raise cancelled
