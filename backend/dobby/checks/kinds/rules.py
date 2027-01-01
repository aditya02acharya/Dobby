"""The result held against the rules in a file that a person wants followed."""

from collections.abc import Sequence
from dataclasses import replace

from dobby.checks.context import CheckContext
from dobby.checks.material import described, measured_facts, shown_text
from dobby.checks.pointing import Pointer
from dobby.checks.records import Subject
from dobby.checks.registry import (
    Checker,
    CheckResult,
    Scope,
    Stage,
    Watch,
    could_not_run,
    failed,
    passed,
)
from dobby.checks.reviewing import RuleVerdict, judge_rules, signed
from dobby.checks.spots import found_at
from dobby.checks.words import ended, listed, quoted
from dobby.contract import CheckMethod, CheckStatus, MaterialUse, Proof, Rule
from dobby.prompts.registry import RenderedPrompt
from dobby.sources.material_rows import MOST_RULES, Item

_WORDS = {
    CheckStatus.PASSED: "Kept",
    CheckStatus.FAILED: "Broken",
    CheckStatus.COULD_NOT_RUN: "Not clear",
}
_NOT_READ = "The rules in {letter} could not be read, so nothing was held against them."
_MORE = "Rules of {letter} after the first {most}, if it has any."
_NONE = "Dobby found no rule in {letter} that a result could be held against."


class RulesFollowed(Checker):
    key = "rules_followed"
    name = "Your rules were followed"
    description = (
        "A reviewer holds the result against every rule of the file you gave for that, and shows "
        "where a rule is kept or broken."
    )
    closes_when = "the result keeps every rule"
    method = CheckMethod.REVIEW
    stage = Stage.REVIEW
    scope = Scope.JOB
    watches = frozenset({Watch.EVERY_FILE, Watch.RULES, Watch.USES})
    since = 2

    def applies(self, subject: Subject) -> bool:
        return bool(_binding(subject.records.material))

    async def run(self, ctx: CheckContext) -> CheckResult:
        """One question for each file, with all its rules, because thirty would be thirty."""
        items = _binding(ctx.records.material)
        results = [await _judge(ctx, item) for item in items]
        worst = next((r for r in results if r.status == CheckStatus.FAILED), None)
        worst = worst or next((r for r in results if r.status != CheckStatus.PASSED), None)
        chosen = worst or results[0]
        return replace(
            chosen,
            proofs=[proof for result in results for proof in result.proofs],
            shows="" if worst else " ".join(result.shows for result in results),
            not_tried=tuple(each for result in results for each in result.not_tried),
            same_model_review=any(result.same_model_review for result in results),
        )


def _binding(items: Sequence[Item]) -> list[Item]:
    return [item for item in items if item.use == MaterialUse.FOLLOW]


async def _judge(ctx: CheckContext, item: Item) -> CheckResult:
    rules = [Rule.model_validate(each) for each in item.row.rules]
    if not rules:
        why = _NONE if item.row.rules_read_at else _NOT_READ
        return could_not_run(
            why.format(letter=item.letter),
            plain=f"No rule was found in {item.name}, so nothing was held against it."
            if item.row.rules_read_at
            else f"The rules in {item.name} could not be read, so nothing was held against them.",
            to_do="Tell Dobby the rules that matter, or accept it as it is.",
            resolution="its rules are named in an instruction, or somebody accepts it as it is",
        )
    deliverables = ctx.records.deliverables
    facts = await measured_facts(ctx, deliverables)

    def ask(part: str) -> RenderedPrompt:
        return ctx.bench.prompts.render(
            "rules_review",
            model=ctx.reviewer.model,
            rules="\n".join(
                f"{n}. {rule.text} (In the file: “{rule.quote}”)" for n, rule in enumerate(rules, 1)
            ),
            deliverable="; ".join(described(each) for each in deliverables),
            content=part,
            facts=facts,
        )

    verdicts = await judge_rules(ctx, await shown_text(ctx, deliverables), ask, rules)
    result = _result(item, rules, verdicts)
    if len(rules) >= MOST_RULES:
        result = replace(result, not_tried=(_MORE.format(letter=item.letter, most=MOST_RULES),))
    wrong = [v for v in verdicts.values() if v.outcome == CheckStatus.FAILED]
    found = await found_at(ctx, [Pointer(v.said.quote) for v in wrong if v.said.quote])
    result = replace(result, spots=found.spots, about=found.about)
    return signed(ctx, result, own=any(v.own for v in verdicts.values()))


def _result(item: Item, rules: Sequence[Rule], verdicts: dict[int, RuleVerdict]) -> CheckResult:
    of = {n: verdicts[n].outcome if n in verdicts else None for n in range(1, len(rules) + 1)}
    broken = [n for n, outcome in of.items() if outcome == CheckStatus.FAILED]
    unclear = [n for n, outcome in of.items() if outcome in (None, CheckStatus.COULD_NOT_RUN)]
    table = _table(item, rules, verdicts)
    if broken:
        first = broken[0]
        more = f" And {len(broken) - 1} more." if len(broken) > 1 else ""
        return failed(
            f"{ended(f'A rule of {item.letter} is broken: {quoted(rules[first - 1].quote)}')} "
            f"{verdicts[first].said.seen}{more}",
            table,
            resolution=f"the result keeps {_numbered(broken)} of {item.letter}",
            plain=f"It breaks a rule of {item.name}: {quoted(rules[first - 1].quote, most=100)}",
        )
    if unclear:
        return could_not_run(
            f"The reviewer could not tell whether {_numbered(unclear)} of {item.letter} "
            f"{'is' if len(unclear) == 1 else 'are'} kept: {quoted(rules[unclear[0] - 1].quote)}",
            table,
            resolution="somebody has looked at it and accepts it, or the rule is made clearer",
            plain=f"Nobody could tell whether it keeps this rule of {item.name}: "
            f"{quoted(rules[unclear[0] - 1].quote, most=100)}",
        )
    every = {1: "the rule", 2: "both rules"}.get(len(rules), f"all {len(rules)} rules")
    if len(rules) >= MOST_RULES:
        every = f"the first {len(rules)} rules"
    shows = f"It keeps {every} of {item.letter}."
    return replace(passed(shows, table), shows=shows)


def _numbered(numbers: Sequence[int]) -> str:
    return f"{'rule' if len(numbers) == 1 else 'rules'} {listed([str(n) for n in numbers])}"


def _table(item: Item, rules: Sequence[Rule], verdicts: dict[int, RuleVerdict]) -> Proof:
    rows = ["Rule\tVerdict\tWhat was seen"]
    for number, rule in enumerate(rules, start=1):
        verdict = verdicts.get(number)
        outcome = _WORDS[verdict.outcome] if verdict else "Not judged"
        if verdict and verdict.said.verdict == "not_concerned":
            outcome = "Does not apply"
        seen = " ".join(verdict.said.seen.split()) if verdict else ""
        place = f" ({rule.place})" if rule.place else ""
        rows.append(f"{number}. {rule.quote}{place}\t{outcome}\t{seen}")
    return Proof(label=f"Rules of {item.letter}", kind="table", content="\n".join(rows))
