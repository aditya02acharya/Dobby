"""What is known about a model, who said so, and which of them to believe."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from dobby.budget.prices import Prices, read_price
from dobby.contract import Capability, Profile, Provenance
from dobby.store.tables import ModelFactRow


class Field(StrEnum):
    INPUT_USD = "input_usd"  # prices are per token, as text
    OUTPUT_USD = "output_usd"
    CACHED_USD = "cached_usd"
    CACHE_WRITE_USD = "cache_write_usd"
    REQUEST_USD = "request_usd"
    PRICE_TIERS = "price_tiers"
    CONTEXT = "context_tokens"
    MAX_OUTPUT = "max_output_tokens"
    TOOLS = "tools"
    TOOL_CHOICE = "tool_choice"
    PARALLEL_TOOLS = "parallel_tools"
    SCHEMA = "structured_output"
    STRICT = "strict_schema"
    JSON_MODE = "json_mode"
    VISION = "vision"
    REASONING = "reasoning"
    EFFORT = "reasoning_effort"  # whether it accepts one, which not every reasoning model does
    TOOL_EFFORT = "tool_effort"  # the only effort it accepts together with tools
    TEMPERATURE = "temperature"
    STREAM_USAGE = "stream_usage"
    OUTPUT_FIELD = "output_field"  # "max_tokens" or "max_completion_tokens"
    WIRE = "wire"  # "chat", "responses" or "messages"
    THINKING = "thinking"  # Messages API: "adaptive" or "none"
    THOUGHTS = "returned_thoughts"  # whether earlier thinking may come back at all
    PROFILE = "profile"
    PAGES = "makes_pages"


LESSONS_LAST = timedelta(days=7)
"""Providers change. What an error once taught is tried again after this time."""

# A person is always right. What was seen in use beats what is written about the model, and the
# newer observation beats the older.
_TRUST = {
    Provenance.PERSON: 3,
    Provenance.PROBE: 2,
    Provenance.LEARNED: 2,
    Provenance.GATEWAY: 1,
    Provenance.CATALOG: 0,
}
_STATED = frozenset({Provenance.GATEWAY, Provenance.CATALOG})
_SMALL_CONTEXT = 32_000
# Nobody publishes how large a model is, and what it costs follows it. At $10 for a million tokens
# and above stand those of the size that made pages well when it was tried. The smaller ones of the
# same makers, which made eleven of eighteen so that somebody would act wrongly, cost half or less.
_LARGE_FROM = Decimal(10) / 1_000_000


@dataclass(frozen=True)
class Fact:
    value: Any
    provenance: Provenance
    note: str = ""


@dataclass(frozen=True)
class Facts:
    """The believed value of each field."""

    known: Mapping[str, Fact]
    stated: Mapping[str, Fact]
    """What is written about the model, believed or not, to show beside what was seen."""

    @classmethod
    def believe(cls, rows: Iterable[ModelFactRow], now: datetime) -> Facts:
        current = [
            row
            for row in rows
            if row.provenance != Provenance.LEARNED or row.at >= now - LESSONS_LAST
        ]
        return cls(_best(current), _best(row for row in current if row.provenance in _STATED))

    def get(self, field: Field) -> Any:
        fact = self.known.get(field)
        return None if fact is None else fact.value

    def provenance(self, field: Field) -> Provenance:
        fact = self.known.get(field)
        return Provenance.UNKNOWN if fact is None else fact.provenance

    def capability(self, field: Field) -> Capability:
        fact = self.known.get(field)
        if fact is None:
            return Capability(value=None, provenance=Provenance.UNKNOWN)
        said = self.stated.get(field)
        return Capability(
            value=bool(fact.value),
            provenance=fact.provenance,
            said=bool(said.value) if said else None,
            said_by=said.provenance if said else Provenance.UNKNOWN,
            note=fact.note,
        )

    def prices(self) -> Prices | None:
        """None unless both directions are known. Half a price would look like a cheap model."""
        incoming, outgoing = self._price(Field.INPUT_USD), self._price(Field.OUTPUT_USD)
        if incoming is None or outgoing is None:
            return None
        # A person's price replaces the gateway's whole price, not one column of it.
        own = Provenance.PERSON in (
            self.known[Field.INPUT_USD].provenance,
            self.known[Field.OUTPUT_USD].provenance,
        )
        if own:
            cached = self.known.get(Field.CACHED_USD)
            own_cached = cached is not None and cached.provenance == Provenance.PERSON
            return Prices(incoming, outgoing, self._price(Field.CACHED_USD) if own_cached else None)
        return Prices(
            input=incoming,
            output=outgoing,
            cached=self._price(Field.CACHED_USD),
            cache_write=self._price(Field.CACHE_WRITE_USD),
            request=self._price(Field.REQUEST_USD) or Prices.request,
            tiers=tuple(self.get(Field.PRICE_TIERS) or ()),
        )

    def price_provenance(self) -> Provenance:
        fact = self.known.get(Field.INPUT_USD)
        return fact.provenance if fact and self.prices() else Provenance.UNKNOWN

    def profile(self) -> Profile:
        """More scaffolding for a model that may need it, until something shows that it does not."""
        if stated := self.get(Field.PROFILE):
            return Profile(stated)
        guided = self.has_small_context or not self.get(Field.TOOLS)
        return Profile.GUIDED if guided else Profile.LEAN

    def makes_pages(self) -> bool:
        """Whether to trust it with pages and drawings. A model that nobody knows to be large is
        taken for a small one, until a person says otherwise."""
        said = self.get(Field.PAGES)
        return self._is_known_to_be_large if said is None else bool(said)

    @property
    def _is_known_to_be_large(self) -> bool:
        """By what is written about it: a person may pay another price for the same model."""
        fact = self.stated.get(Field.OUTPUT_USD) or self.known.get(Field.OUTPUT_USD)
        price = read_price(fact.value) if fact else None
        thinks = self.get(Field.REASONING) is True
        is_dear = price is not None and price >= _LARGE_FROM
        return is_dear and thinks and self.profile() == Profile.LEAN

    @property
    def has_small_context(self) -> bool:
        return (self.get(Field.CONTEXT) or _SMALL_CONTEXT) < _SMALL_CONTEXT

    def _price(self, field: Field) -> Decimal | None:
        return read_price(self.get(field))


def _best(rows: Iterable[ModelFactRow]) -> dict[str, Fact]:
    best: dict[str, ModelFactRow] = {}
    for row in rows:
        rival = best.get(row.field)
        if rival is None or _rank(row) > _rank(rival):
            best[row.field] = row
    return {field: Fact(row.value, row.provenance, row.note) for field, row in best.items()}


def _rank(row: ModelFactRow) -> tuple[int, datetime]:
    return _TRUST.get(row.provenance, -1), row.at
