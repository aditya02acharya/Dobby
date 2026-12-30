"""A model this gateway serves: its published card and its behaviour."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .reply import Reply
from .request import ModelRequest, Wire
from .usage import Price

Behaviour = Callable[[ModelRequest], Reply]

WIRE_PATHS: dict[Wire, str] = {
    "chat": "/v1/chat/completions",
    "responses": "/v1/responses",
    "messages": "/v1/messages",
}
USUAL_PRICE = Price.per_million("1", "4")
CREATED = 1_798_588_800  # 30 December 2026


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    description: str
    respond: Behaviour | None  # None: a person or agent answers through the relay
    price: Price | None = USUAL_PRICE
    answers_as: str = ""  # for routers: the model that really answers
    billed_at: Price | None = None  # for routers: that model's price
    context_tokens: int | None = 200_000
    max_output_tokens: int | None = 32_000
    tools: bool = True
    structured: bool = True
    vision: bool = False
    reasoning: bool = False
    wires: tuple[Wire, ...] = ("chat", "responses")

    def card(self) -> dict[str, Any]:
        """The model as OpenRouter's /models lists it."""
        inputs = ["text", "image"] if self.vision else ["text"]
        card: dict[str, Any] = {
            "id": self.id,
            "canonical_slug": self.id,
            "name": self.name,
            "description": self.description,
            "created": CREATED,
            "context_length": self.context_tokens,
            "architecture": {
                "modality": f"{'+'.join(inputs)}->text",
                "input_modalities": inputs,
                "output_modalities": ["text"],
                "tokenizer": "Other",
                "instruct_type": None,
            },
            "top_provider": {
                "context_length": self.context_tokens,
                "max_completion_tokens": self.max_output_tokens,
                "is_moderated": False,
            },
            "per_request_limits": None,
            "default_parameters": None,
            "supported_voices": None,
            "supported_parameters": self._parameters(),
            "endpoints": [WIRE_PATHS[wire] for wire in self.wires],
            "expiration_date": None,
        }
        if self.price:
            card["pricing"] = {"prompt": self.price.prompt, "completion": self.price.completion}
        if self.reasoning:
            card["reasoning"] = {
                "mandatory": False,
                "default_enabled": True,
                "default_effort": "medium",
                "supported_efforts": ["high", "medium", "low", "none"],
            }
        return card

    def _parameters(self) -> list[str]:
        names = ["max_tokens", "temperature", "stop"]
        if self.tools:
            names += ["tools", "tool_choice", "parallel_tool_calls"]
        if self.structured:
            names += ["response_format", "structured_outputs"]
        if self.reasoning:
            names += ["reasoning", "reasoning_effort", "include_reasoning"]
        return names
