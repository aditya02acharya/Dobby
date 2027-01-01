"""What a reviewer makes of the claims, and whether conflicts between sources are told."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace

from dobby.checks.context import CheckContext
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Stage, Watch, could_not_run, failed, passed
from dobby.checks.reviewing import judge_requirement
from dobby.checks.spots import about_claims, of_claims
from dobby.checks.vouching import without_vouching
from dobby.checks.words import count, every, quoted
from dobby.contract import CheckMethod, CheckStatus, Claim, ClaimKind, Conflict, Proof, Support
from dobby.evidence.figures import Figure, figures
from dobby.evidence.locate import SearchableText, locate
from dobby.evidence.marks import without_markers
from dobby.sources.programs import results_over

from .citations import FACTUAL, named, without_barred
from .every_file import text_proof

_NUMBERED = re.compile(r"(?<=“)Conclusion \d+ \(\w+\): ")  # as `_with_basis` writes it
_MOST_PRINTED = 6_000  # characters of what programs printed about one file


class CitationsSupport(Checker):
    key = "citations_support"
    name = "Sources support the claims"
    description = (
        "A reviewer who sees only the claim and the passage agrees that one supports the other."
    )
    closes_when = "every claim says no more than its passages do"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS, Watch.SUPPORT})
    settles = frozenset({Watch.SUPPORT})

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and bool(subject.records.claims)

    async def run(self, ctx: CheckContext) -> CheckResult:
        claims, review = await ctx.reviewed_claims()
        claims = [without_barred(claim, ctx.records.barred) for claim in claims]
        judged = [claim for claim in claims if claim.evidence and claim.kind != ClaimKind.UNKNOWN]
        wrong = {claim.number: why for claim in judged if (why := _unsupported(claim))}
        unjudged = [claim for claim in judged if claim.number not in wrong and not _backed(claim)]
        reviewers = {each.reviewer for claim in judged for each in claim.evidence if each.reviewer}
        own = any(each.same_model_review for claim in judged for each in claim.evidence)
        own = own or (bool(judged) and ctx.reviewer.same_model)
        if wrong:
            lines = [f"{named(c)}: {wrong[c.number]}" for c in judged if c.number in wrong]
            first = next(claim for claim in judged if claim.number in wrong)
            result = failed(
                f"{count(len(wrong), 'claim')} of {len(judged)} not supported. First: {lines[0]}",
                text_proof("Claims", lines),
                plain=f"This is not what its source says: {quoted(first.text, most=120)}",
            )
            spots = await of_claims(ctx, wrong)
            result = replace(result, spots=spots, about=about_claims(wrong))
        elif unjudged:
            why = review.stopped_by or "The reviewer gave no usable answer."
            result = could_not_run(
                f"{count(len(unjudged), 'claim')} of {len(judged)} was not judged. {why}",
                text_proof("Claims", [named(claim) for claim in unjudged]),
            )
        elif judged and review.stopped_by:
            # The search for contrary evidence can only make a verdict worse, so without it
            # "supported" is not yet known.
            result = could_not_run(
                f"Each of the {count(len(judged), 'cited claim')} agrees with its own passage, "
                f"but the rest of what was read was not searched for objections. "
                f"{review.stopped_by}"
            )
        elif judged:
            hold = every(len(judged), "cited claim", one="is", many="are")
            result = passed(f"{hold} supported.")
        else:
            result = passed("No claim here rests on a passage, so there was nothing to judge.")
        return replace(result, reviewer=", ".join(sorted(reviewers)), same_model_review=own)


def _backed(claim: Claim) -> bool:
    return any(each.support == Support.SUPPORTED for each in claim.evidence)


def _unsupported(claim: Claim) -> str:
    """Why the claim fails. "" when it holds, or when nobody could judge it."""
    verdicts = {each.support: each for each in claim.evidence}
    for verdict, words in (
        (Support.CONTRADICTED, "the source says otherwise"),
        (Support.OVERSTATED, "it says more than the source"),
    ):
        if each := verdicts.get(verdict):
            return f"{words}. {each.support_note}".strip()
    if _backed(claim) or verdicts.keys() & {Support.NOT_JUDGED, Support.ERROR}:
        return ""
    each = verdicts.get(Support.PARTIAL) or next(iter(verdicts.values()))
    words = (
        "only part of it is in the source"
        if Support.PARTIAL in verdicts
        else "the passage is about something else"
    )
    return f"{words}. {each.support_note}".strip()


class ConclusionsFollow(Checker):
    """A claim that rests on other claims has no passage, so the review of passages skips it."""

    key = "conclusions_follow"
    name = "Conclusions follow from what they rest on"
    description = (
        "Calculations and conclusions of the agent's own were held against the claims and the "
        "working they are said to come from."
    )
    closes_when = "each conclusion says no more than what it rests on"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS})

    def applies(self, subject: Subject) -> bool:
        return super().applies(subject) and bool(subject.records.claims)

    async def run(self, ctx: CheckContext) -> CheckResult:
        claims = await ctx.claims()
        by_number = {claim.number: claim for claim in claims}
        own = [
            claim
            for claim in claims
            if not claim.evidence
            and claim.kind != ClaimKind.UNKNOWN
            and claim.number not in ctx.records.weighed
        ]
        if not own:
            return passed("Every claim here rests on a passage of its own.")
        given = _guesses(ctx.records) | await _printed(ctx, own)
        result = await judge_requirement(
            ctx,
            without_vouching("\n\n".join(_with_basis(each, by_number, given) for each in own)),
            lambda part: ctx.bench.prompts.render(
                "clause_review",
                model=ctx.reviewer.model,
                clause="Every conclusion in this list follows from what is given under it, and "
                "says no more than that.",
                how_checked="Take each conclusion by itself. Quote the first one that does not "
                "follow, or says more. If all of them follow, quote the boldest.",
                deliverable="conclusions of the writer's own, taken out of the deliverable by code",
                content=part,
                facts="",
            ),
        )
        plain = quote(result, "This does not follow from what it rests on:")
        wrong = _pointed_to(result, own)
        return replace(
            result,
            plain=_NUMBERED.sub("", plain),
            spots=await of_claims(ctx, wrong),
            about=about_claims(wrong),
        )


def _pointed_to(result: CheckResult, conclusions: Sequence[Claim]) -> list[int]:
    """Which conclusion a reviewer found wrong, by the words it copied from the list."""
    where = _pointed_at(result)
    if result.status != CheckStatus.FAILED or not where:
        return []
    named = [each.number for each in conclusions if f"Conclusion {each.number} (" in where]
    return (named or [each.number for each in conclusions if where in each.text])[:1]


def _pointed_at(result: CheckResult) -> str:
    return next((each.content for each in result.proofs if each.label == "Where"), "")


async def _printed(ctx: CheckContext, claims: Sequence[Claim]) -> dict[str, str]:
    """The files that claims rest on, by letter, with what programs reported about them: that a
    program read a file does not say that it printed this figure."""
    found = {}
    async with ctx.bench.database.session() as session:
        for item in ctx.records.material:
            stated = [f for c in claims if item.letter in c.guesses for f in figures(c.text)]
            results = await results_over(session, ctx.records.job.id, item) if stated else []
            shown = "\n".join(dict.fromkeys(each for each in results if _states(each, stated)))
            if len(shown) > _MOST_PRINTED:
                lines = [line for line in shown.splitlines() if _states(line, stated)]
                shown = "\n".join(lines)[:_MOST_PRINTED]
            if shown:
                found[item.letter] = f"{item.name}, which a program read. It reported:\n{shown}"
    return found


def _states(printed: str, wanted: Sequence[Figure]) -> bool:
    return any(a.agrees(b) or a.rounds(b) for a in wanted for b in figures(printed))


def _guesses(records: JobRecords) -> dict[str, str]:
    """What the work assumes or a program read, by the name under which a claim can rest on it."""
    found = {f"p{each.number}": each.answer or each.assumption for each in records.questions}
    found |= {f"line {each.number}": each.text for each in records.active_clauses}
    return found | {each.letter: f"{each.name}, which a program read" for each in records.material}


def _with_basis(claim: Claim, claims: dict[int, Claim], guesses: Mapping[str, str]) -> str:
    lines = [f"Conclusion {claim.number} ({claim.kind}): {claim.text}"]
    lines += [f"  Working: {claim.working}"] if claim.working else []
    lines += [f"  Rests on: {claims[number].text}" for number in claim.inputs if number in claims]
    lines += [f"  Rests on, as given: {guesses[ref]}" for ref in claim.guesses if ref in guesses]
    lines += [f"  Code noticed: {warning}" for warning in claim.warnings]
    return "\n".join(lines)


def quote(result: CheckResult, about: str) -> str:
    """The sentence that a reviewer pointed to, behind words that say what is wrong with it."""
    where = _pointed_at(result)
    failed_there = result.status == CheckStatus.FAILED and where
    return f"{about} {quoted(where.lstrip('- '), most=120)}" if failed_there else ""


class ConflictsDisclosed(Checker):
    key = "conflicts_disclosed"
    name = "Disagreements are shown"
    description = "Where sources disagree on something the text relies on, it says what each says."
    closes_when = "the text gives both sides and says what that means for the conclusion"
    stage = Stage.REVIEW  # after the claim review, which looks for disagreements
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS, Watch.CONFLICTS})
    settles = frozenset({Watch.CONFLICTS})

    async def run(self, ctx: CheckContext) -> CheckResult:
        why = ""
        if ctx.records.claims:
            _, review = await ctx.reviewed_claims()
            why = review.stopped_by
            if review.errors and not why:
                why = "The reviewer gave no usable answer."
        cited = {claim.id for claim in await ctx.claims()}
        conflicts = [
            each
            for each in await ctx.bench.conflicts.of_job(ctx.records.job.id)
            if not each.claim_ids or cited & set(each.claim_ids)
        ]
        text = await ctx.text()
        hidden = [each for each in conflicts if not _both_sides_in(text, each)]
        if why and not hidden:
            return could_not_run(f"The search for disagreements was not finished. {why}")
        if not conflicts:
            return passed("No disagreement was found between the sources it relies on.")
        if not hidden:
            return passed(f"{count(len(conflicts), 'disagreement')} explained in the text.")
        result = failed(
            f"The text does not say that sources disagree: {hidden[0].summary}",
            *[
                Proof(
                    label=each.summary,
                    kind="table",
                    content="\n".join(
                        f"{side.value}\t{side.note}".strip() for side in each.positions
                    ),
                )
                for each in hidden
            ],
        )
        at_stake = {id_ for each in hidden for id_ in each.claim_ids}
        numbers = [each.number for each in ctx.records.claims if each.id in at_stake]
        return replace(
            result,
            spots=await of_claims(ctx, numbers),
            about=(*(f"conflict:{each.id}" for each in hidden), *about_claims(numbers)),
        )


def _both_sides_in(text: str, conflict: Conflict) -> bool:
    searchable, numbers = SearchableText(without_markers(text)), figures(text)

    def told(value: str) -> bool:
        wanted = figures(value)
        if wanted:
            return all(any(each.agrees(other) for other in numbers) for each in wanted)
        return locate(searchable, value).found

    values = list(dict.fromkeys(side.value for side in conflict.positions if side.value.strip()))
    return sum(told(value) for value in values) >= min(2, len(values))
