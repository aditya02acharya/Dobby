"""Why a call was not paid for."""

from decimal import Decimal

from dobby.core.errors import LimitReached


class BudgetExceeded(LimitReached):
    """The call could cost more than is left. Nothing was sent."""

    code = "budget_exceeded"

    def __init__(
        self,
        message: str,
        *,
        scope: str,
        needed: Decimal,
        available: Decimal,
        underway: Decimal = Decimal(0),
    ) -> None:
        super().__init__(message, scope=scope, needed_usd=str(needed), available_usd=str(available))
        self.scope = scope  # "job" | "day"
        self.needed = needed
        self.available = available
        self.underway = underway  # set aside for other calls, which usually cost far less

    @property
    def may_pass(self) -> bool:
        """Whether there could be enough once the calls under way are settled."""
        return self.available < self.needed <= self.available + self.underway


class PriceUnknown(LimitReached):
    """Nobody can say what the call would cost, and a spending limit applies."""

    code = "price_unknown"
