"""Checks that need judgement, made by a reviewer that starts from nothing."""

from collections.abc import Sequence
from dataclasses import replace

from dobby.checks.context import CheckContext
from dobby.checks.headings import HEADLINE
from dobby.checks.later import accepted_words, requirement_words
from dobby.checks.material import (
    agreed_words,
    brief_text,
    described,
    focus,
    guesses_text,
    instruction_words,
    later_words,
    measured_facts,
    other_files,
    told_above,
)
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Stage, Watch
from dobby.checks.reviewing import find_problems, judge_requirement
from dobby.checks.seeing import not_seen, pictures_of, unseen, view_of
from dobby.checks.vouching import without_vouching
from dobby.contract import CheckMethod, CheckStatus
from dobby.core.errors import DobbyError
from dobby.gateway.errors import ImagesUnsupported
from dobby.jobs.instructions import for_last_check
from dobby.prompts.registry import RenderedPrompt
from dobby.store.tables import CommandRow, DeliverableRow

_WORST_FIRST = (CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN)
_BLIND = "The review model cannot look at pictures."
_ONLY_WORDS = "Only the words of “{title}” were judged: the review model cannot look at pictures."
_ELSEWHERE = " (Judged elsewhere; here only for what it changes.)"


async def _requirement(
    ctx: CheckContext, deliverables: Sequence[DeliverableRow], clause: str, how_checked: str
) -> CheckResult:
    """Judge from the words first, and from the pages when the words cannot tell."""
    facts = await measured_facts(ctx, deliverables)
    named = "; ".join(described(each) for each in deliverables)

    def ask(part: str) -> RenderedPrompt:
        return ctx.bench.prompts.render(
            "clause_review",
            model=ctx.reviewer.model,
            clause=clause,
            how_checked=how_checked,
            deliverable=named,
            content=part,
            facts=facts,
        )

    above = told_above(ctx.records, deliverables)
    view = await view_of(ctx, deliverables)
    text = "\n\n".join(filter(None, [view.text, above]))
    try:
        result = await judge_requirement(ctx, text, ask, pictures=view.pictures)
    except ImagesUnsupported as error:
        if not view.may_do_without:
            raise unseen(deliverables[0], _BLIND) from error
        result = await judge_requirement(ctx, text, ask)
    result = replace(result, not_tried=not_seen(view))
    if result.status != CheckStatus.COULD_NOT_RUN or view.pictures:
        return result
    try:
        pictures = await pictures_of(ctx, deliverables)
        return await judge_requirement(ctx, text, ask, pictures=pictures)
    except ImagesUnsupported:
        return replace(result, summary=f"{result.summary} {_BLIND}")
    except DobbyError:
        return result  # the pages are a second chance; the first answer stands


class RequirementMet(Checker):
    key = "requirement_met"
    name = "Requirement"
    description = "An independent reviewer reads the result itself and shows where this is met."
    closes_when = "a reviewer can show where the requirement is met"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    scope = Scope.CLAUSE
    watches = frozenset({Watch.FILE, Watch.CLAUSE, Watch.ACTIONS, Watch.ABOVE})

    async def run(self, ctx: CheckContext) -> CheckResult:
        clause = ctx.subject.clause
        if clause is None:
            raise ValueError("This check needs a clause.")
        row = next((each for each in ctx.records.checks if each.id == ctx.check_id), None)
        words = "\n".join(filter(None, [requirement_words(clause), accepted_words(row)]))
        return await _requirement(ctx, ctx.subject.deliverables, words, clause.how_checked)


class RequestAnswered(Checker):
    """Holds the result to the person's own words, in case the brief lost some of them."""

    key = "request_answered"
    name = "The whole request is answered"
    description = (
        "A reviewer compares the result with your request, word by word, and not with the brief."
    )
    closes_when = "every part of the request is dealt with, or the result says why it is not"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    scope = Scope.JOB
    watches = frozenset({Watch.EVERY_FILE, Watch.BRIEF, Watch.ACTIONS, Watch.ABOVE})

    async def run(self, ctx: CheckContext) -> CheckResult:
        """In several questions after many instructions: nobody holds a result to sixty at once.
        Those that lines of the brief stand for are judged with their lines."""
        records = ctx.records
        said_since = for_last_check(records.own_instructions, records.clauses, records.job.round)
        first, *more = said_since or [[]]
        said = [_said_from(records, first, 0), agreed_words(records)]
        clause = (
            f"The result does everything this request asks for.\nRequest: {records.job.request}"
        )
        if later := "\n".join(filter(None, said)):
            clause += f"\nWhat the person said afterwards, which counts more:\n{later}"
        clauses = [clause] + [
            "The result does everything that the person said after their request.\n"
            f"{_said_from(records, group, group[0].number)}"
            for group in more
        ]
        how = (
            "List the parts of the request and look for each. Something that the result openly "
            "says it could not establish, with the reason, is dealt with."
        )
        results = [await _requirement(ctx, records.deliverables, each, how) for each in clauses]
        return next(
            (result for status in _WORST_FIRST for result in results if result.status == status),
            replace(results[0], proofs=[proof for each in results for proof in each.proofs]),
        )


def _said_from(records: JobRecords, group: Sequence[CommandRow], start: int) -> str:
    """The instructions of one question among all that were said since, because a later one may
    have changed them, be it that it is judged in another question or with its line."""
    asked = {each.id for each in group}
    since = [each for each in records.own_instructions if each.number >= start]
    said = [
        instruction_words(records, [each]) + ("" if each.id in asked else _ELSEWHERE)
        for each in since
    ]
    if len(since) > len(group):
        said.append(
            "They stand in the order in which they were said. Where two disagree, the later one "
            "counts and the earlier one no longer holds."
        )
    return "\n".join(said)


class ReadsWell(Checker):
    key = "reader_review"
    name = "Stands up to a critical reader"
    description = (
        "A reviewer reads it as its audience would and looks for what would mislead them: "
        "contradictions, conclusions that do not follow, gaps that are not named."
    )
    closes_when = "nothing in it would mislead its reader"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    is_second_opinion = True
    watches = frozenset({Watch.FILE, Watch.PURPOSE, Watch.HEADLINE})

    def applies(self, subject: Subject) -> bool:
        return subject.deliverable is not None and not subject.records.is_direct

    async def run(self, ctx: CheckContext) -> CheckResult:
        deliverable, records = ctx.deliverable, ctx.records
        checks = await measured_facts(ctx, [deliverable])
        others = await other_files(ctx, deliverable)
        guesses = guesses_text(records)
        named = f"{described(deliverable)}. Look above all at {focus(deliverable.kind)}."

        def ask(part: str) -> RenderedPrompt:
            return ctx.bench.prompts.render(
                "deliverable_review",
                model=ctx.reviewer.model,
                request=f"{records.job.request}\n{later_words(records)}".strip(),
                brief=brief_text(records),
                guesses=guesses,
                deliverable=named,
                content=part,
                checks=checks,
                others=others,
            )

        view = await view_of(ctx, [deliverable], look=True)
        content = view.text
        if records.headline:  # a part of what is judged, so that a problem can point to it
            content += f"\n\n{HEADLINE}\n{without_vouching(records.headline)}"
        good = "The reviewer found nothing that would mislead its reader."
        try:
            result = await find_problems(ctx, content, ask, good=good, pictures=view.pictures)
            return replace(result, not_tried=not_seen(view))
        except ImagesUnsupported as error:
            if not view.may_do_without:
                raise unseen(deliverable, _BLIND) from error
        result = await find_problems(ctx, content, ask, good=good)
        return replace(result, not_tried=(_ONLY_WORDS.format(title=deliverable.title),))
