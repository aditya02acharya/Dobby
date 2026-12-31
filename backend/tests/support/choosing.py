"""Ordinary choices, for the tests of weighing them."""

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from dobby.choices.matter import YES_OR_NO, Criterion, Matter, Option, Value
from dobby.contract import Importance

type Given = float | tuple[float, float] | None


def criterion(
    name: str,
    better: Literal["high", "low"] = "low",
    importance: str = "some",
    unit: str = "",
    **more: Any,
) -> Criterion:
    return Criterion(name=name, better=better, unit=unit, importance=Importance(importance), **more)


def matter(
    criteria: Sequence[Criterion], options: Mapping[str, Sequence[Given]], **more: Any
) -> Matter:
    return Matter(
        question="Which one should we take?",
        criteria=tuple(criteria),
        options=tuple(
            Option(name=name, values=tuple(value(each) for each in values))
            for name, values in options.items()
        ),
        **more,
    )


def value(given: Given) -> Value:
    if given is None:
        return Value()
    low, high = given if isinstance(given, tuple) else (given, given)
    return Value(low=low, high=high, claim=1)


PRICE = criterion("price", importance="much", unit="€", said="price matters a lot")
WAIT = criterion("delivery time", importance="some", unit="weeks", said="and time a bit")
SUPPLIERS = matter(
    [PRICE, WAIT],
    {"Brandt": (48_000, 8), "Kranz": (44_000, 14), "Vogel": (56_000, 9)},
)
BALCONY = criterion("balcony", "high", "little", YES_OR_NO)
