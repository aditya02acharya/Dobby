"""Estimated tokens and what they cost."""

import json
import math
from dataclasses import dataclass
from decimal import Decimal

from .request import ModelRequest, ToolCall

CHARACTERS_PER_TOKEN = 4
TOKENS_PER_IMAGE = 1000
TOKENS_PER_MESSAGE = 4


@dataclass(frozen=True)
class Price:
    """USD per token, as strings exactly like OpenRouter publishes them."""

    prompt: str
    completion: str

    @property
    def fixed(self) -> bool:
        return Decimal(self.prompt) >= 0 and Decimal(self.completion) >= 0

    @classmethod
    def per_million(cls, prompt: str, completion: str) -> Price:
        return cls(*(format(Decimal(value) / 1_000_000, "f") for value in (prompt, completion)))


@dataclass(frozen=True)
class Usage:
    prompt: int
    completion: int
    reasoning: int = 0
    cost: Decimal | None = None  # None when the gateway does not say
    cache_read: int = 0  # both are part of `prompt`
    cache_written: int = 0

    @property
    def total(self) -> int:
        return self.prompt + self.completion


def count_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARACTERS_PER_TOKEN)


def completion_tokens(text: str, calls: tuple[ToolCall, ...]) -> int:
    return count_tokens(text) + sum(count_tokens(call.name + call.arguments) for call in calls)


def prompt_tokens(request: ModelRequest) -> int:
    total = 0
    for message in request.messages:
        total += TOKENS_PER_MESSAGE + completion_tokens(message.text, message.tool_calls)
        total += message.images * TOKENS_PER_IMAGE
    for tool in request.tools:
        total += count_tokens(tool.name + tool.description + json.dumps(tool.parameters))
    if request.output:
        total += count_tokens(json.dumps(request.output.schema))
    return total


def measure(
    request: ModelRequest,
    text: str,
    calls: tuple[ToolCall, ...],
    reasoning: str,
    price: Price | None,
) -> Usage:
    prompt = prompt_tokens(request)
    thought = count_tokens(reasoning)
    completion = thought + completion_tokens(text, calls)
    cost = None
    if price and price.fixed:
        cost = prompt * Decimal(price.prompt) + completion * Decimal(price.completion)
    return Usage(prompt, completion, thought, cost)
