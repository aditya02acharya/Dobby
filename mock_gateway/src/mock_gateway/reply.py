"""What a model says, and how (or how badly) the gateway delivers it."""

from dataclasses import dataclass, field, replace
from typing import Any, Literal

from .request import ToolCall


@dataclass(frozen=True)
class Delivery:
    """Wire-level behaviour. The defaults are a well-behaved provider."""

    call_index: Literal["normal", "zero", "missing"] = "normal"
    repeat_ids: bool = False  # send id and name in every fragment instead of once
    ending: Literal["normal", "silent", "error"] = "normal"
    report_usage: bool = True
    seconds: float = 0.0  # spread over the stream, or waited before a plain response


@dataclass(frozen=True)
class Reply:
    text: str = ""
    calls: tuple[ToolCall, ...] = ()
    reasoning: str = ""  # visible thinking
    sealed: str = ""  # opaque reasoning the client must send back unchanged
    finish: str = ""  # empty derives "tool_calls" or "stop"
    delivery: Delivery = field(default_factory=Delivery)

    def delivered(self, **changes: Any) -> Reply:
        """The same reply with some delivery settings changed."""
        return replace(self, delivery=replace(self.delivery, **changes))
