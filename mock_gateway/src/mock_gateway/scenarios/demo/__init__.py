"""Models that play one whole, believable job against the fixture web: the demonstration.

Any of them can play any part, so the choice of a default, a small and a review model in Dobby
changes prices and names, not behaviour.
"""

from ...model import Model
from ...settings import Settings
from ...usage import Price
from .play import play

_ABOUT = "Scripted, not a model. Plays a rehearsed job about an invented town. "


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="demo/lead",
            name="Demonstration lead",
            description=f"{_ABOUT}Does the work.",
            respond=play,
            price=Price.per_million("3", "15"),
        ),
        Model(
            id="demo/reviewer",
            name="Demonstration reviewer",
            description=f"{_ABOUT}Reviews the result with fresh eyes.",
            respond=play,
            price=Price.per_million("2", "10"),
        ),
        Model(
            id="demo/small",
            name="Demonstration small",
            description=f"{_ABOUT}Reads the request and writes summaries.",
            respond=play,
            price=Price.per_million("0.3", "1.2"),
            context_tokens=64_000,
            max_output_tokens=8_000,
        ),
    ]
