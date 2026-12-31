"""Whether what is recommended is what the weighing came to."""

from dobby.checks.context import CheckContext
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Watch, failed, passed
from dobby.checks.words import quoted
from dobby.choices.agreement import disagreement, marked
from dobby.choices.view import matter_of
from dobby.contract import CheckMethod


class RecommendationMatches(Checker):
    key = "recommendation_matches"
    name = "The recommendation is the one that was worked out"
    description = (
        "The sentence that recommends names the option that comes first, or says why another one "
        "is better, and calls a close result close."
    )
    closes_when = "the text recommends what comes first, or says why not"
    method = CheckMethod.CODE
    scope = Scope.JOB
    watches = frozenset({Watch.EVERY_FILE, Watch.CHOICES})

    def applies(self, subject: Subject) -> bool:
        return bool(subject.records.choices)

    async def run(self, ctx: CheckContext) -> CheckResult:
        written = [each for each in ctx.records.deliverables if ctx.records.version(each)]
        texts = [await ctx.text(each) for each in written]
        for row in ctx.records.choices:
            matter = matter_of(row)
            found = [each for text in texts for each in marked(text, row.claim_number)]
            if not found and not matter.of_people:
                return failed(
                    f"No sentence is marked with [^c{row.claim_number}] as the recommendation for "
                    f"{quoted(matter.question)}.",
                    plain=f"The text does not say what it recommends for {quoted(matter.question)}",
                )
            if problem := disagreement(matter, found):
                return failed(problem, plain=problem)
        return passed("What is recommended is what comes first when the options are weighed.")
