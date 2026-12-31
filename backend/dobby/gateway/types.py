"""What goes into a model call and what comes out, whichever API carries it."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from dobby.contract import SpendPurpose
from dobby.prompts.registry import RenderedPrompt

type OnText = Callable[[str], Awaitable[None]]
"""Receives all the text so far, not only what is new, so losing one does no harm."""

type OnCall = Callable[[str, str], Awaitable[None]]
"""Receives the name of the tool call being written, and its arguments so far: unfinished JSON."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema of an object

    @classmethod
    def of(cls, name: str, description: str, arguments: type[BaseModel]) -> ToolSpec:
        return cls(name, description, arguments.model_json_schema())


@dataclass
class ModelCall:
    """One question to a model.

    `messages` are chat-completions messages. An assistant message is sent back exactly as
    `ModelTurn.raw` gave it; what only its author may see again is removed for other models.

    Keep `system`, `tools` and earlier messages the same from call to call, and in the same order:
    providers charge far less for a beginning they have already read.
    """

    model_ref: str  # "gateway_id/model_id"
    messages: list[dict[str, Any]]
    purpose: SpendPurpose
    system: str = ""
    tools: list[ToolSpec] = field(default_factory=list)
    tool_choice: str = "auto"  # "auto" | "none" | "required" | the name of one tool
    parallel_tools: bool = True
    job_id: str | None = None
    strand_id: str | None = None
    run_id: str = ""  # for calls without a job: the comparison or evaluation it is part of
    max_output: int | None = None  # the most; less when the remaining money or context needs it
    reasoning_effort: str | None = None
    temperature: float | None = None
    prompts: Sequence[RenderedPrompt] = field(kw_only=True)
    """What its instructions were made from. `ModelClient` notes it on the job. There is no default,
    so that whoever writes a call has to say it, also when there is none."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    error: str | None = None  # why it cannot be run, in words to give back to the model


class Finish(StrEnum):
    """Why the model stopped. Only the first two are answers it meant to give."""

    STOP = "stop"
    TOOL_CALLS = "tool_calls"
    LENGTH = "length"  # cut off at the output limit
    CONTENT_FILTER = "content_filter"  # cut off by the provider
    REFUSAL = "refusal"  # the model declined; the text says why, if it did


@dataclass(frozen=True)
class Usage:
    """What a call used. `reported` is False when nobody said, which is not the same as nothing."""

    input_tokens: int = 0  # all of them, including cached
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0  # all of them, including reasoning
    reasoning_tokens: int = 0
    cost_usd: Decimal | None = None  # as reported by the gateway
    reported: bool = False
    provider: str = ""
    generation_id: str = ""


@dataclass(frozen=True)
class ModelTurn:
    text: str
    tool_calls: list[ToolCall]
    raw: dict[str, Any]  # the assistant message to store and send back
    finish: Finish
    usage: Usage
    model: str  # the model that really answered, by the gateway's own name
    provider: str
    reasoning: str = ""  # readable thinking, if the model shares it
    notes: tuple[str, ...] = ()  # what was done differently from what was asked, in words
