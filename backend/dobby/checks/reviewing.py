"""Asking an independent model, and believing it only where it can be verified.

The reviewer starts from nothing: it sees the requirement, the deliverable and what code measured,
never the agent's account of its work. Its verdict counts only when it points to a place that code
can find.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from dobby.contract import CheckStatus, EffectiveLimits, Proof, Rule, Settings
from dobby.gateway.errors import ContentRefused, InvalidAnswer
from dobby.prompts.registry import RenderedPrompt
from dobby.prompts.schemas import (
    ClauseJudgement,
    Placed,
    Problem,
    Review,
    RuleJudgement,
    RulesReview,
)

from .asking import Said, ask_once, over_parts, worked
from .asking import ask as put
from .context import CheckContext, Reviewer
from .pointing import Pointer, Shown
from .records import JobRecords
from .registry import CheckResult, could_not_run, failed, passed
from .seeing import Picture, named
from .spots import Found, found_at
from .words import quoted

_MOST_AGAIN = 5  # objections of one answer that are asked about on their own

type Ask = Callable[[str], RenderedPrompt]
"""Makes the prompt for one part of the material."""


def choose_reviewer(records: JobRecords, settings: Settings) -> Reviewer:
    """The review model if the limits permit it; otherwise the job's own, which is then said."""
    own = records.job.model
    wanted = records.job.review_model or settings.review_model or own
    chosen = wanted if _permitted(wanted, records.limits) else own
    second = settings.review_model or ""
    if second == chosen or not _permitted(second, records.limits) or worked(records, second):
        second = ""
    # Work begun by a model that was changed meanwhile is that model's own as well.
    return Reviewer(chosen, worked(records, chosen), second)


def _permitted(ref: str, limits: EffectiveLimits) -> bool:
    return not limits.allowed_models or ref in limits.allowed_models


async def judge_requirement(
    ctx: CheckContext, material: str, ask: Ask, *, pictures: Sequence[Picture] = ()
) -> CheckResult:
    """Met only if some part shows where, and no part shows a place where it is broken."""

    async def one(part: str) -> Said[ClauseJudgement]:
        content = named(part, pictures)
        shown = _shown(content, pictures)
        return await put(
            ctx, ask(content), ClauseJudgement, pictures, lambda said: _unfound_quote(said, shown)
        )

    verdicts = await over_parts(material, one)

    def sign(said: Said[ClauseJudgement], result: CheckResult) -> CheckResult:
        own = any(each.own for each in verdicts)
        return signed(ctx, result, own=own, by=said.model)

    broken = [v for v in verdicts if v.said.verdict == "not_met" and v.pointed and _where(v.said)]
    if broken:
        where = _where(broken[0].said)
        found = await found_at(ctx, [where] if where else [], pictures)
        return sign(broken[0], _not_met(broken[0].said, _told(where, pictures), found))
    met = [each for each in verdicts if each.said.verdict == "met" and each.pointed]
    if met:
        said = met[0].said
        where = Proof(label="Where", kind="text", content=_told(_where(said), pictures))
        return sign(met[0], passed(said.seen, where))
    absent = [v for v in verdicts if v.said.verdict == "not_met" and not _where(v.said)]
    if absent:
        return sign(absent[0], _not_met(absent[0].said, "", Found()))
    first = verdicts[0].said
    if first.verdict == "cannot_tell":
        needs = first.missing or first.seen
        unclear = could_not_run(f"The reviewer could not tell from the text. {needs}")
        return sign(verdicts[0], replace(unclear, other_reading=first.other_reading))
    nowhere = could_not_run(
        f"The reviewer called this “{first.verdict.replace('_', ' ')}” but could not show "
        "where, so its answer does not count.",
        Proof(label="What it said", kind="text", content=first.seen),
    )
    return sign(verdicts[0], replace(nowhere, own_fault=True))


async def find_problems(
    ctx: CheckContext, material: str, ask: Ask, *, good: str, pictures: Sequence[Picture] = ()
) -> CheckResult:
    """Fails on a serious problem that can be found where the reviewer says it is.

    `good` is the summary when nothing serious was found.
    """

    async def one(part: str) -> tuple[Said[Review], Shown]:
        content = named(part, pictures)
        shown, asked = _shown(content, pictures), ask(content)
        answer = await put(
            ctx,
            asked,
            Review,
            pictures,
            lambda said: _unfound_places(said, shown),
            place=lambda said: _place_again(ctx, said, shown, asked, pictures),
        )
        return answer, shown

    reviews = await over_parts(material, one)
    serious = [(each, shown) for review, shown in reviews for each in review.said.blocking]
    real = [problem for problem, shown in serious if shown.shows(_pointer(problem))]
    minor = [each for review, _ in reviews for each in review.said.problems if not each.must_fix]
    if real:
        more = f" And {len(real) - 1} more." if len(real) > 1 else ""
        found = await found_at(ctx, [_pointer(each) for each in real], pictures)
        result = failed(
            f"{_label(real[0], pictures)}: {real[0].problem}{more}",
            *[_problem_proof(problem, pictures) for problem in real],
            resolution=_put_right(real[0].fix) or "the reviewer's objections are dealt with",
            plain=real[0].problem,
        )
        result = replace(result, spots=found.spots, about=found.about)
    elif serious:
        result = could_not_run(
            "The reviewer objected, but pointed to words that are not in the file, so nothing "
            "could be confirmed.",
            *[_problem_proof(problem, pictures) for problem, _ in serious],
        )
        result = replace(result, own_fault=True)
    else:
        notes = f" It suggested {len(minor)} smaller improvements." if minor else ""
        result = passed(good + notes, *[_problem_proof(problem, pictures) for problem in minor])
    own, judges = any(review.own for review, _ in reviews), {r.model for r, _ in reviews}
    return signed(ctx, result, own=own, by=", ".join(sorted(judges)))


async def _place_again(
    ctx: CheckContext,
    review: Review,
    shown: Shown,
    asked: RenderedPrompt,
    pictures: Sequence[Picture],
) -> Review:
    """Asks about each serious objection without a place whether it holds, and where. Whoever is
    asked has nothing to defend, and is shown all that the reviewer was: an objection can rest on
    the request or on another file, and would seem untrue to somebody who sees only the work."""
    kept, left = [], _MOST_AGAIN
    for problem in review.problems:
        if not problem.must_fix or shown.shows(_pointer(problem)) or not left:
            kept.append(problem)
            continue
        left -= 1
        prompt = ctx.bench.prompts.render(
            "place_again",
            model=ctx.reviewer.model,
            problem=problem.problem,
            where=str(_pointer(problem)),
            shown=asked.user,
        )
        try:
            again = await ask_once(ctx, prompt, Placed, pictures)
        except InvalidAnswer, ContentRefused:
            kept.append(problem)
            continue
        if again.holds:
            at = Pointer(again.where, again.picture, again.part)
            place = {"where": at.words, "picture": at.picture, "part": at.part}
            kept.append(problem.model_copy(update=place) if shown.shows(at) else problem)
    return review.model_copy(update={"problems": kept})


async def judge_rules(
    ctx: CheckContext, material: str, ask: Ask, rules: Sequence[Rule]
) -> dict[int, RuleVerdict]:
    """A verdict for each rule by its number, from 1. What nobody judged is missing.

    As with a requirement: a breach that can be pointed to counts wherever it is, and something
    that is absent from one part may stand in another.
    """

    async def one(part: str) -> tuple[Said[RulesReview], Shown]:
        shown = Shown(part)

        def unfound(said: RulesReview) -> list[str]:
            judged = {each.rule for each in said.judgements}
            return [
                *(f"(nothing was said about rule {n})" for n in _numbers(rules) - judged),
                *(j.quote for j in said.judgements if j.quote and not shown.has(j.quote)),
            ]

        return await put(ctx, ask(part), RulesReview, (), unfound), shown

    verdicts: dict[int, RuleVerdict] = {}
    for review, shown in await over_parts(material, one):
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


# --- Whether its places exist ------------------------------------------------------------


def _shown(content: str, pictures: Sequence[Picture]) -> Shown:
    return Shown(content, [each.page for each in pictures])


def _pointer(problem: Problem) -> Pointer:
    return Pointer(problem.where, problem.picture, problem.part)


def _where(said: ClauseJudgement) -> Pointer | None:
    return Pointer(said.quote, said.picture, said.part) if said.quote or said.picture else None


def _unfound_quote(said: ClauseJudgement, shown: Shown) -> list[str]:
    where = _where(said)
    if where is None:
        return ["(nothing was quoted)"] if said.verdict == "met" else []
    return [] if shown.shows(where) else [str(where)]


def _unfound_places(review: Review, shown: Shown) -> list[str]:
    """Nothing is missing once one serious objection has its place: that one decides."""
    places = [_pointer(each) for each in review.blocking]
    lost = [str(each) for each in places if not shown.shows(each)]
    return lost if len(lost) == len(places) else []


# --- What came of it ----------------------------------------------------------------------


def signed(
    ctx: CheckContext, result: CheckResult, *, own: bool = False, by: str = ""
) -> CheckResult:
    """With who judged it: `by`, or the reviewer of the job. `own` when a model that did the work
    turned out to have answered."""
    if result.status == CheckStatus.COULD_NOT_RUN and not result.resolution:
        result = replace(result, resolution="a reviewer can say where, or a person accepts it")
    return replace(
        result,
        reviewer=by or ctx.reviewer.model,
        same_model_review=own or (not by and ctx.reviewer.same_model),
    )


def _not_met(said: ClauseJudgement, where: str, found: Found) -> CheckResult:
    proofs = [Proof(label="Where", kind="text", content=where)] if where else []
    result = failed(said.seen or said.missing, *proofs, resolution=_put_right(said.missing))
    return replace(result, spots=found.spots, about=found.about, other_reading=said.other_reading)


def _told(where: Pointer | None, pictures: Sequence[Picture]) -> str:
    """The words, or what in which page: nobody has looked up words that come with a picture."""
    if where is None:
        return ""
    number = _shown("", pictures).picture_of(where)
    if not number or not where.part:
        return where.words
    shown = pictures[number - 1]
    place = f"Page {shown.page}" if shown.page else shown.shows
    return f"{place}: {where.part}" if place else where.part


def _put_right(words: str) -> str:
    """A reviewer names a thing or gives an order. Both are read after "closes when"."""
    return f"this is put right: {words}" if words else ""


def _label(problem: Problem, pictures: Sequence[Picture]) -> str:
    told = _told(_pointer(problem), pictures)
    return quoted(told, most=80) if told == problem.where else told


def _problem_proof(problem: Problem, pictures: Sequence[Picture]) -> Proof:
    text = f"{problem.problem}\nTo put it right: {problem.fix}" if problem.fix else problem.problem
    return Proof(label=_label(problem, pictures), kind="text", content=text)
