"""One question to a reviewer, and what is tried until its answer points to a place that exists."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel

from dobby.contract import SpendPurpose
from dobby.core.errors import DobbyError, LimitReached
from dobby.gateway.errors import (
    ContentRefused,
    ContextOverflow,
    ImagesUnsupported,
    InvalidAnswer,
    ModelError,
)
from dobby.gateway.served import is_same_model
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import RenderedPrompt

from .context import CannotCheck, CheckContext
from .headings import of_part
from .records import JobRecords
from .seeing import Picture

_PART = 150_000  # characters in one question; halved when the model cannot take that much
_SMALLEST_PART = 12_000
_MOST_PARTS = 8
_OVERLAP = 1_000

_NO_USABLE_ANSWER = (InvalidAnswer, ContentRefused, ContextOverflow, ImagesUnsupported)


@dataclass(frozen=True)
class Said[T: BaseModel]:
    said: T
    pointed: bool  # every place that its verdict needs exists
    model: str  # which was asked
    own: bool  # a model that did the work gave it, whatever name was asked


async def ask[T: BaseModel](
    ctx: CheckContext,
    prompt: RenderedPrompt,
    schema: type[T],
    pictures: Sequence[Picture],
    unfound: Callable[[T], Sequence[str]],
    *,
    place: Callable[[T], Awaitable[T]] | None = None,
) -> Said[T]:
    """Three tries at most: the question, the places in it that do not exist, and the question once
    more to somebody who has not heard the first answer.

    `place` looks for the missing places itself. Without it, the reviewer answers again.
    """
    call = _call(ctx, ctx.reviewer.model, prompt, _with_pictures(prompt, pictures))
    why_none: ModelError | None = None
    try:
        first = await _answer(ctx, call, schema, unfound)
    except (InvalidAnswer, ContentRefused) as error:
        first, why_none = None, error
    second = first
    if first and place:
        placed = await place(first.said)
        second = replace(first, said=placed, pointed=not unfound(placed))
    elif first and not first.pointed:
        second = await _corrected(ctx, call, schema, unfound, first)
    if second and second.pointed:
        return second
    fresh = replace(call, model_ref=ctx.reviewer.second or ctx.reviewer.model)
    try:
        third = await _answer(ctx, fresh, schema, unfound)
    except DobbyError as error:
        # Another model that cannot be had is no reason to wait: the check never depended on it.
        is_in_the_way = isinstance(error, LimitReached) or not ctx.reviewer.second
        if is_in_the_way and not isinstance(error, _NO_USABLE_ANSWER):
            raise
        if second is None:
            raise why_none or error from error
        return second
    return third if third.pointed or second is None else second


async def _corrected[T: BaseModel](
    ctx: CheckContext,
    call: ModelCall,
    schema: type[T],
    unfound: Callable[[T], Sequence[str]],
    first: Said[T],
) -> Said[T]:
    listed = "\n".join(f"- {each}" for each in unfound(first.said)[:5])
    again = [
        *call.messages,
        {"role": "assistant", "content": first.said.model_dump_json()},
        {
            "role": "user",
            "content": "These words are not in the content, or are too few to show one place:\n"
            f"{listed}\n"
            "Lines that start with === are headings put in by code and are not part of it. "
            "Answer again. Copy the words exactly, or change your answer if they are not there. "
            "What only an attached picture shows has its number and part instead.",
        },
    ]
    try:
        return await _answer(ctx, replace(call, messages=again), schema, unfound)
    except InvalidAnswer:
        return first


async def _answer[T: BaseModel](
    ctx: CheckContext, call: ModelCall, schema: type[T], unfound: Callable[[T], Sequence[str]]
) -> Said[T]:
    asked = await ctx.bench.models.structured_answer(call, schema)
    own = any(worked(ctx.records, each) for each in (asked.turn.model, call.model_ref) if each)
    return Said(asked.value, not unfound(asked.value), call.model_ref, own)


async def ask_once[T: BaseModel](
    ctx: CheckContext, prompt: RenderedPrompt, schema: type[T], pictures: Sequence[Picture]
) -> T:
    call = _call(ctx, ctx.reviewer.model, prompt, _with_pictures(prompt, pictures))
    return await ctx.bench.models.structured(call, schema)


def _call(
    ctx: CheckContext, model: str, prompt: RenderedPrompt, messages: list[dict[str, Any]]
) -> ModelCall:
    return ModelCall(
        model_ref=model,
        system=prompt.text,
        messages=messages,
        prompts=(prompt,),
        purpose=SpendPurpose.REVIEW,
        job_id=ctx.records.job.id,
    )


def _with_pictures(prompt: RenderedPrompt, pictures: Sequence[Picture]) -> list[dict[str, Any]]:
    if not pictures:
        return prompt.messages()
    parts: list[dict[str, Any]] = [{"type": "text", "text": prompt.user}]
    parts += [{"type": "image_url", "image_url": {"url": each.url}} for each in pictures]
    return [{"role": "user", "content": parts}]


def worked(records: JobRecords, model: str) -> bool:
    """Whether it is one of those that did the work, also under another name of the same model."""
    return any(is_same_model(worker, model) for worker in records.worked_by)


# --- What is too long for one question ------------------------------------------------------


async def over_parts[T](material: str, one: Callable[[str], Awaitable[T]]) -> list[T]:
    """Ask about the whole, or about overlapping parts of what is too long for one question."""
    size = _PART
    while True:
        parts = _split(material, size)
        if len(parts) > _MOST_PARTS:
            raise CannotCheck(
                "The deliverable is too long for the review model.",
                resolution="a review model with a larger context has read it",
            )
        try:
            return [await one(part) for part in _headed(parts)]
        except ContextOverflow:
            size = min(size, len(material)) // 2
            if size < _SMALLEST_PART:
                raise


def _headed(parts: Sequence[str]) -> list[str]:
    if len(parts) == 1:
        return list(parts)
    return [f"{of_part(n, len(parts))}\n{part}" for n, part in enumerate(parts, start=1)]


def _split(material: str, size: int) -> list[str]:
    if len(material) <= size:
        return [material]
    parts, start = [], 0
    while start < len(material):
        end = start + size
        if end < len(material):
            end = max(material.rfind("\n", start + size // 2, end), start + size // 2)
        parts.append(material[start:end])
        if end >= len(material):
            break
        start = max(end - _OVERLAP, start + 1)
    return parts
