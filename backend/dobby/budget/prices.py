"""Prices per token, and what a call costs at them."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from dobby.gateway.types import Usage

_IN_A_TIER = {
    "input": "prompt",
    "output": "completion",
    "cached": "input_cache_read",
    "cache_write": "input_cache_write",
}
# What providers that charge for writing to a cache ask, as a share of the price of other input.
_USUAL_WRITE = Decimal("1.25")


@dataclass(frozen=True)
class Prices:
    """US dollars per token. A price that is not known is None and never zero."""

    input: Decimal
    output: Decimal
    cached: Decimal | None = None  # None: charged like other input, which is the safe assumption
    cache_write: Decimal | None = None
    request: Decimal = Decimal(0)  # per call, whatever its length
    tiers: Sequence[dict[str, Any]] = ()  # the gateway's own price list for special cases

    def cost(self, usage: Usage) -> Decimal:
        """The cost of what was used, which is exact only if the prices are."""
        prices = self._for_length(usage.input_tokens)
        special = usage.cached_tokens + usage.cache_write_tokens
        fresh = max(usage.input_tokens - special, 0)
        return (
            prices.request
            + fresh * prices.input
            + usage.cached_tokens * _or(prices.cached, prices.input)
            + usage.cache_write_tokens * _or(prices.cache_write, prices.input * _USUAL_WRITE)
            + usage.output_tokens * prices.output
        )

    @property
    def dearer_from(self) -> int | None:
        """Tokens of a question from which on everything costs more."""
        steps = [
            _starts_at(tier)
            for tier in self.tiers
            if _starts_at(tier) > 0 and max(_prices(tier, "prompt"), default=0) > self.input
        ]
        return min(steps, default=None)

    def _for_length(self, input_tokens: int) -> Prices:
        """Many models charge more for everything once the input is long."""
        reached = [tier for tier in self.tiers if 0 < _starts_at(tier) <= input_tokens]
        if not reached:
            return self
        tier = max(reached, key=_starts_at)
        prices = {field: read_price(tier.get(name)) for field, name in _IN_A_TIER.items()}
        return replace(self, **{field: p for field, p in prices.items() if p is not None})

    def most(self, input_tokens: int, output_tokens: int) -> Decimal:
        """The most a call of this size can cost, whichever special case applies."""
        prices_in = [self.input, _or(self.cache_write, self.input)]
        prices_out = [self.output]
        for tier in self.tiers:
            if _starts_at(tier) <= input_tokens:
                prices_in += _prices(tier, "prompt", "input_cache_write")
                prices_out += _prices(tier, "completion")
        return self.request + input_tokens * max(prices_in) + output_tokens * max(prices_out)


_ABSURD = 1_000_000  # dollars; more than the ledger can add up, and more than any call costs


def read_price(value: object) -> Decimal | None:
    """A published price or cost. Missing, negative and unbelievable ones are unknown."""
    if value is None or isinstance(value, bool):
        return None
    try:
        price = Decimal(str(value))
    except ArithmeticError:
        return None
    return price if price.is_finite() and 0 <= price < _ABSURD else None


def _or(price: Decimal | None, otherwise: Decimal) -> Decimal:
    return otherwise if price is None else price


def _starts_at(tier: dict[str, Any]) -> int:
    start = tier.get("min_prompt_tokens")
    return start if isinstance(start, int) else 0


def _prices(tier: dict[str, Any], *names: str) -> list[Decimal]:
    return [price for name in names if (price := read_price(tier.get(name))) is not None]
