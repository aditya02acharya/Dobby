"""Asking an independent model, and believing it only where it can be verified.

The reviewer starts from nothing: it sees the requirement, the deliverable and what code measured,
never the agent's account of its work. Its verdict counts only when it points to a place that code
can find.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from pydantic import BaseModel

from dobby.contract import CheckStatus, EffectiveLimits, Proof, Rule, Settings, SpendPurpose
from dobby.gateway.errors import ContextOverflow, InvalidAnswer
from dobby.gateway.served import is_same_model
from dobby.gateway.types import ModelCall
from dobby.prompts.registry import RenderedPrompt
from dobby.prompts.schemas import ClauseJudgement, Problem, Review, RuleJudgement, RulesReview

from .context import CannotCheck, CheckContext, Reviewer
from .headings import of_part
from .pointing import Shown
from .records import JobRecords
from .registry import CheckResult, could_not_run, failed, passed
from .words import quoted

_PART = 150_000  # characters in one question; halved when the model cannot take that much
_SMALLEST_PART = 12_000
_MOST_PARTS = 8
MOST_PICTURES = 8  # in one question
_OVERLAP = 1_000

type Ask = Callable[[str], RenderedPrompt]
"""Makes the prompt for one part of the material."""


def choose_reviewer(records: JobRecords, settings: Settings) -> Reviewer:
    """The review model if the limits permit it; otherwise the job's own, which is then said."""
    own = records.job.model
    wanted = records.job.review_model or settings.review_model or own
    chosen = wanted if _permitted(wanted, records.limits) else own
    # Work begun by a model that was changed meanwhile is that model's own as well.
    return Reviewer(chosen, _worked(records, chosen))


def _worked(records: JobRecords, model: str) -> bool:
    """Whether it is one of those that did the work, also under another name of the same model."""
    return any(is_same_model(worker, model) for worker in records.worked_by)


def _permitted(ref: str, limits: EffectiveLimits) -> bool:
    return not limits.allowed_models or ref in limits.allowed_models


async def judge_requirement(
    ctx: CheckContext, material: str, ask: Ask, *, pictures: Sequence[str] = ()
) -> CheckResult:
    """Met only if some part shows where, and no part shows a place where it is broken."""

    async def one(part: str) -> _Said[ClauseJudgement]:
        return await _ask(
            ctx,
            ask(part),
            ClauseJudgement,
            pictures,
            lambda said: _unfound_quote(said, Shown(part)),
        )

    verdicts = await _over_parts(material, one)
    sign = partial(signed, ctx, own=any(each.own for each in verdicts))
    broken = [v for v in verdicts if v.said.verdict == "not_met" and v.said.quote and v.pointed]
    if broken:
        return sign(_not_met(broken[0].said))
    met = [each for each in verdicts if each.said.verdict == "met" and each.pointed]
    if met:
        said = met[0].said
        return sign(passed(said.seen, Proof(label="Where", kind="text", content=said.quote)))
    absent = [v for v in verdicts if v.said.verdict == "not_met" and not v.said.quote]
    if absent:
        return sign(_not_met(absent[0].said))
    first = verdicts[0].said
    if first.verdict == "cannot_tell":
        needs = first.missing or first.seen
        return sign(could_not_run(f"The reviewer could not tell from the text. {needs}"))
    return sign(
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

    async def one(part: str) -> tuple[_Said[Review], Shown]:
        shown = Shown(part)
        answer = await _ask(
            ctx, ask(part), Review, pictures, lambda said: _unfound_places(said, shown)
        )
        return answer, shown

    reviews = await _over_parts(material, one)
    serious = [(each, shown) for review, shown in reviews for each in review.said.blocking]
    real = [problem for problem, shown in serious if shown.has(problem.where)]
    minor = [each for review, _ in reviews for each in review.said.problems if not each.must_fix]
    if real:
        more = f" And {len(real) - 1} more." if len(real) > 1 else ""
        result = failed(
            f"{quoted(real[0].where, most=80)}: {real[0].problem}{more}",
            *[_problem_proof(problem) for problem in real],
            resolution=_put_right(real[0].fix) or "the reviewer's objections are dealt with",
            plain=real[0].problem,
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
    return signed(ctx, result, own=any(review.own for review, _ in reviews))


async def judge_rules(
    ctx: CheckContext, material: str, ask: Ask, rules: Sequence[Rule]
) -> dict[int, RuleVerdict]:
    """A verdict for each rule by its number, from 1. What nobody judged is missing.

    As with a requirement: a breach that can be pointed to counts wherever it is, and something
    that is absent from one part may stand in another.
    """

    async def one(part: str) -> tuple[_Said[RulesReview], Shown]:
        shown = Shown(part)

        def unfound(said: RulesReview) -> list[str]:
            judged = {each.rule for each in said.judgements}
            return [
                *(f"(nothing was said about rule {n})" for n in _numbers(rules) - judged),
                *(j.quote for j in said.judgements if j.quote and not shown.has(j.quote)),
            ]

        return await _ask(ctx, ask(part), RulesReview, (), unfound), shown

    verdicts: dict[int, RuleVerdict] = {}
    for review, shown in await _over_parts(material, one):
        for each in review.said.judgements:
            verdict = RuleVerdict(
                each, pointed=bool(each.quote) and shown.has(each.quote), own=review.own
            )
            known = verdicts.get(each.rule)
            if each.rule in _numbers(rules) and (known is None or verdict.weight > known.weight):
                verdicts[each.rule] = verdict
    return verdicts


def _numbers(rules: Sequence[Rule]) -> set[int]:
    return set(range(1, len(rules) + 1))


@dataclass(frozen=True)
class RuleVerdict:
    said: RuleJudgement
    pointed: bool
    own: bool = False

    @property
    def outcome(self) -> CheckStatus:
        """A verdict without a place that exists does not count, unless something is absent."""
        match self.said.verdict:
            case "kept" if self.pointed:
                return CheckStatus.PASSED
            case "broken" if self.pointed or not self.said.quote:
                return CheckStatus.FAILED
            case "not_concerned":
                return CheckStatus.PASSED
        return CheckStatus.COULD_NOT_RUN

    @property
    def weight(self) -> int:
        """Which of several parts of a long work decides."""
        if self.outcome == CheckStatus.FAILED:
            return 4 if self.pointed else 2
        if self.outcome == CheckStatus.PASSED:
            return 3 if self.pointed else 0
        return 1


# --- One question -------------------------------------------------------------------


@dataclass(frozen=True)
class _Said[T: BaseModel]:
    said: T
    pointed: bool  # every place it points to exists
    own: bool  # a model that did the work gave it, whatever name was asked


async def _ask[T: BaseModel](
    ctx: CheckContext,
    prompt: RenderedPrompt,
    schema: type[T],
    pictures: Sequence[str],
    unfound: Callable[[T], Sequence[str]],
) -> _Said[T]:
    """It gets one chance to correct places that do not exist."""
    call = ModelCall(
        model_ref=ctx.reviewer.model,
        system=prompt.text,
        messages=_with_pictures(prompt, pictures),
        purpose=SpendPurpose.REVIEW,
        job_id=ctx.records.job.id,
    )
    asked = await ctx.bench.models.structured_answer(call, schema)
    answer, own = asked.value, _worked(ctx.records, asked.turn.model or ctx.reviewer.model)
    await ctx.bench.prompts.record(ctx.records.job.id, prompt)
    missing = unfound(answer)
    if not missing:
        return _Said(answer, pointed=True, own=own)
    listed = "\n".join(f"- {each}" for each in missing[:5])
    again = [
        *call.messages,
        {"role": "assistant", "content": answer.model_dump_json()},
        {
            "role": "user",
            "content": "These words are not in the content, or are too few to show one place:\n"
            f"{listed}\n"
            "Lines that start with === are headings put in by code and are not part of it. "
            "Answer again. Copy the words exactly, or change your answer if they are not there.",
        },
    ]
    try:
        second = await ctx.bench.models.structured(replace(call, messages=again), schema)
    except InvalidAnswer:
        return _Said(answer, pointed=False, own=own)
    return _Said(second, pointed=not unfound(second), own=own)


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


# --- What came of it ----------------------------------------------------------------------


def signed(ctx: CheckContext, result: CheckResult, *, own: bool = False) -> CheckResult:
    """With who judged it. `own` when a model that did the work turned out to have answered."""
    if result.status == CheckStatus.COULD_NOT_RUN and not result.resolution:
        result = replace(result, resolution="a reviewer can say where, or a person accepts it")
    return replace(
        result, reviewer=ctx.reviewer.model, same_model_review=own or ctx.reviewer.same_model
    )


def _not_met(said: ClauseJudgement) -> CheckResult:
    proofs = [Proof(label="Where", kind="text", content=said.quote)] if said.quote else []
    return failed(said.seen or said.missing, *proofs, resolution=_put_right(said.missing))


def _put_right(words: str) -> str:
    """A reviewer names a thing or gives an order. Both are read after "closes when"."""
    return f"this is put right: {words}" if words else ""


def _problem_proof(problem: Problem) -> Proof:
    text = f"{problem.problem}\nTo put it right: {problem.fix}" if problem.fix else problem.problem
    return Proof(label=quoted(problem.where, most=80), kind="text", content=text)
