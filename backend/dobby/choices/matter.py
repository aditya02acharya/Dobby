"""A choice as it is stored: options, what counts, and what is known. Code computes the rest."""

import re
from collections.abc import Iterable
from decimal import Decimal
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from dobby.contract import Importance

YES_OR_NO = "yes or no"


class _Stored(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)


class Criterion(_Stored):
    name: str  # as within a sentence: "delivery time"
    unit: str = ""
    better: Literal["high", "low"]
    limit: float | None = None  # the worst value that will do
    limit_said: str = ""  # the person's words that set it
    importance: Importance
    said: str = ""
    set_by: str = ""  # on the page. What they say later may be read instead, nothing else
    set_at: AwareDatetime | None = None

    @property
    def is_assumed(self) -> bool:
        """Nobody said how much it counts."""
        return not (self.said or self.set_by)

    @property
    def limit_in_words(self) -> str:
        if self.limit is None:
            return ""
        if self.unit == YES_OR_NO:
            return "a must"
        return f"at {'least' if self.better == 'high' else 'most'} {shown(self.limit, self.unit)}"


class Value(_Stored):
    """What an option has in one criterion. Without figures, nobody knows it, and it stays so."""

    low: float | None = None
    high: float | None = None  # the same as `low` unless it is a range
    claim: int | None = None
    reason: str = ""

    @property
    def is_known(self) -> bool:
        return self.low is not None

    @property
    def ends(self) -> tuple[float, float]:
        if self.low is None or self.high is None:
            raise ValueError("An unknown value has no ends.")
        return self.low, self.high

    @property
    def middle(self) -> float:
        """What it is taken to be."""
        return sum(self.ends) / 2

    def in_words(self, unit: str) -> str:
        if not self.is_known:
            return ""
        low, high = self.ends
        if low == high:
            return shown(low, unit)
        return f"{shown(low, '')} to {shown(high, unit)}"


class Option(_Stored):
    name: str
    values: tuple[Value, ...]  # one for each criterion, in the same order


class Instead(_Stored):
    """The agent recommends another option than the one that comes first, and says why."""

    option: str
    because: str


class Matter(_Stored):
    question: str
    of_people: bool = False
    criteria: tuple[Criterion, ...] = Field(min_length=1)
    options: tuple[Option, ...] = Field(min_length=2)
    instead: Instead | None = None

    def with_importance(self, name: str, importance: Importance, **origin: Any) -> Matter:
        """The same choice, when one thing counts more or less."""
        criteria = tuple(
            each.model_copy(update={"importance": importance, **origin})
            if each.name == name
            else each
            for each in self.criteria
        )
        return self.model_copy(update={"criteria": criteria})


def named_in(text: str, options: Iterable[str]) -> list[str]:
    """The options that a text names, in the order it does. "Plan A plus" is not "Plan A"."""
    names = {each.casefold(): each for each in options}
    either = "|".join(re.escape(each) for each in sorted(names, key=len, reverse=True))
    found = re.findall(rf"(?<!\w)({either})(?:['’]?s)?(?!\w)", text.casefold())
    return list(dict.fromkeys(names[each] for each in found))


def shown(value: float, unit: str) -> str:
    """ "48,000 €", "8 weeks", "Yes"."""
    if unit == YES_OR_NO:
        return "Yes" if value else "No"
    number = f"{Decimal(repr(float(value))).normalize():,f}"
    if not unit:
        return number
    if unit == "%":
        return f"{number}%"
    if value == 1 and unit.isascii() and unit.isalpha() and unit.endswith("s"):
        unit = unit[:-1]
    return f"{number} {unit}"
