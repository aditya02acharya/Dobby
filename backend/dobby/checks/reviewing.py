"""Asking an independent model, and believing it only where it can be verified.

The reviewer starts from nothing: it sees the requirement, the deliverable and what code measured,
never the agent's account of its work. Its verdict counts only when it points to a place that code
can find.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from pydantic import BaseModel

from dobby.contract import CheckStatus, EffectiveLimits, Proof, Settings, SpendPurpose
from dobby.evidence.review import same_model
from dobby.gateway.errors import ContextOverflow, InvalidAnswer
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import RenderedPrompt
from dobby.prompts.schemas import ClauseJudgement, Problem, Review

from .context import CannotCheck, CheckContext, Reviewer
from .pointing import Shown
from .records import JobRecords
from .registry import CheckResult, could_not_run, failed, passed
from .words import quoted

_PART = 150_000  # characters in one question; halved when the model cannot take that much
_SMALLEST_PART = 12_000
_MOST_PARTS = 8
_OVERLAP = 1_000

type Ask = Callable[[str], RenderedPrompt]
"""Makes the prompt for one part of the material."""


def choose_reviewer(records: JobRecords, settings: Settings) -> Reviewer:
    """The review model if the limits permit it; otherwise the job's own, which is then said."""
    own = records.job.model
    wanted = records.job.review_model or settings.review_model or own
    chosen = wanted if _permitted(wanted, records.limits) else own
    # Work begun by a model that was changed meanwhile is that model's own as well.
    return Reviewer(chosen, any(same_model(chosen, worker) for worker in records.worked_by))


def _permitted(ref: str, limits: EffectiveLimits) -> bool:
    return not limits.allowed_models or ref in limits.allowed_models


async def judge_requirement(
    ctx: CheckContext, material: str, ask: Ask, *, pictures: Sequence[str] = ()
) -> CheckResult:
    """Met only if some part shows where, and no part shows a place where it is broken."""

    async def one(part: str) -> _Verdict:
        judgement, pointed = await _ask(
            ctx,
            ask(part),
            ClauseJudgement,
            pictures,
            lambda said: _unfound_quote(said, Shown(part)),
        )
        return _Verdict(judgement, pointed)

    verdicts = await _over_parts(material, one)
    broken = [v for v in verdicts if v.said.verdict == "not_met" and v.said.quote and v.pointed]
    if broken:
        return _signed(ctx, _not_met(broken[0].said))
    met = [each for each in verdicts if each.said.verdict == "met" and each.pointed]
    if met:
        said = met[0].said
        return _signed(
            ctx, passed(said.seen, Proof(label="Where", kind="text", content=said.quote))
        )
    absent = [v for v in verdicts if v.said.verdict == "not_met" and not v.said.quote]
    if absent:
        return _signed(ctx, _not_met(absent[0].said))
    first = verdicts[0].said
    if first.verdict == "cannot_tell":
        needs = first.missing or first.seen
        return _signed(ctx, could_not_run(f"The reviewer could not tell from the text. {needs}"))
    return _signed(
        ctx,
        could_not_run(
            f"The reviewer called this “{first.verdict.replace('_', ' ')}” but could not show "
            "where, so its answer does not count.",
            Proof(label="What it said", kind="text", content=first.seen),
        ),
    )


async def find_problems(
    ctx: CheckContext, material: str, ask: Ask, *, good: str, pictures: Sequence[str] = ()
) -> CheckResult:
    """Fails on a serious problem that can be found where the reviewer says it is.

    `good` is the summary when nothing serious was found.
    """

    async def one(part: str) -> tuple[Review, Shown]:
        shown = Shown(part)
        review, _ = await _ask(
            ctx, ask(part), Review, pictures, lambda said: _unfound_places(said, shown)
        )
        return review, shown

    reviews = await _over_parts(material, one)
    serious = [(each, shown) for review, shown in reviews for each in review.blocking]
    real = [problem for problem, shown in serious if shown.has(problem.where)]
    minor = [each for review, _ in reviews for each in review.problems if not each.must_fix]
    if real:
        more = f" And {len(real) - 1} more." if len(real) > 1 else ""
        result = failed(
            f"{quoted(real[0].where, most=80)}: {real[0].problem}{more}",
            *[_problem_proof(problem) for problem in real],
            resolution=_put_right(real[0].fix) or "the reviewer's objections are dealt with",
        )
    elif serious:
        result = could_not_run(
            "The reviewer objected, but pointed to words that are not in the file, so nothing "
            "could be confirmed.",
            *[_problem_proof(problem) for problem, _ in serious],
        )
    else:
        notes = f" It suggested {len(minor)} smaller improvements." if minor else ""
        result = passed(good + notes, *[_problem_proof(problem) for problem in minor])
    return _signed(ctx, result)


# --- One question -------------------------------------------------------------------


@dataclass(frozen=True)
class _Verdict:
    said: ClauseJudgement
    pointed: bool


async def _ask[T: BaseModel](
    ctx: CheckContext,
    prompt: RenderedPrompt,
    schema: type[T],
    pictures: Sequence[str],
    unfound: Callable[[T], Sequence[str]],
) -> tuple[T, bool]:
    """The answer, and whether every place it points to exists. It gets one chance to correct."""
    call = ModelCall(
        model_ref=ctx.reviewer.model,
        system=prompt.text,
        messages=_with_pictures(prompt, pictures),
        purpose=SpendPurpose.REVIEW,
        job_id=ctx.records.job.id,
    )
    answer = await ctx.bench.models.structured(call, schema)
    await ctx.bench.prompts.record(ctx.records.job.id, prompt)
    missing = unfound(answer)
    if not missing:
        return answer, True
    listed = "\n".join(f"- {each}" for each in missing[:5])
    again = [
        *call.messages,
        {"role": "assistant", "content": answer.model_dump_json()},
        {
            "role": "user",
            "content": f"These words are not in the content:\n{listed}\n"
            "Lines that start with === name a file and are not part of it. "
            "Answer again. Copy the words exactly, or change your answer if they are not there.",
        },
    ]
    try:
        second = await ctx.bench.models.structured(replace(call, messages=again), schema)
    except InvalidAnswer:
        return answer, False
    return second, not unfound(second)


def _with_pictures(prompt: RenderedPrompt, pictures: Sequence[str]) -> list[dict[str, Any]]:
    if not pictures:
        return prompt.messages()
    parts: list[dict[str, Any]] = [{"type": "text", "text": prompt.user}]
    parts += [{"type": "image_url", "image_url": {"url": each}} for each in pictures]
    return [{"role": "user", "content": parts}]


def _unfound_quote(said: ClauseJudgement, shown: Shown) -> list[str]:
    if said.verdict == "met" and not said.quote:
        return ["(nothing was quoted)"]
    return [said.quote] if said.quote and not shown.has(said.quote) else []


def _unfound_places(review: Review, shown: Shown) -> list[str]:
    return [each.where for each in review.blocking if not shown.has(each.where)]


async def _over_parts[T](material: str, one: Callable[[str], Awaitable[T]]) -> list[T]:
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
            return [await one(part) for part in parts]
        except ContextOverflow:
            size = min(size, len(material)) // 2
            if size < _SMALLEST_PART:
                raise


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


# --- What came of it ----------------------------------------------------------------------


def _signed(ctx: CheckContext, result: CheckResult) -> CheckResult:
    if result.status == CheckStatus.COULD_NOT_RUN and not result.resolution:
        result = replace(result, resolution="a reviewer can say where, or a person accepts it")
    return replace(result, reviewer=ctx.reviewer.model, same_model_review=ctx.reviewer.same_model)


def _not_met(said: ClauseJudgement) -> CheckResult:
    proofs = [Proof(label="Where", kind="text", content=said.quote)] if said.quote else []
    return failed(said.seen or said.missing, *proofs, resolution=_put_right(said.missing))


def _put_right(words: str) -> str:
    """A reviewer names a thing or gives an order. Both are read after "closes when"."""
    return f"this is put right: {words}" if words else ""


def _problem_proof(problem: Problem) -> Proof:
    text = f"{problem.problem}\nTo put it right: {problem.fix}" if problem.fix else problem.problem
    return Proof(label=quoted(problem.where, most=80), kind="text", content=text)
