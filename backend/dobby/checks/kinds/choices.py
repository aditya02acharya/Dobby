"""Whether what is recommended is what the weighing came to."""

import re
from collections.abc import Sequence

from dobby.checks.context import CheckContext
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Watch, failed, passed
from dobby.checks.words import quoted
from dobby.choices.agreement import disagreement, marked
from dobby.choices.matter import named_in
from dobby.choices.view import matter_of
from dobby.choices.weighing import Weighed
from dobby.contract import CheckMethod
from dobby.store.tables import ChoiceRow

_SENTENCE = re.compile(r"[^.!?\n]+[.!?]*")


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
        is_dropped = False
        for row in ctx.records.choices:
            matter = matter_of(row)
            found = [each for text in texts for each in marked(text, row.claim_number)]
            if not found and _may_be_dropped(ctx, row, texts):
                is_dropped = True
                continue
            if not found and not matter.of_people:
                return failed(
                    f"No sentence is marked with [^c{row.claim_number}] as the recommendation for "
                    f"{quoted(matter.question)}.",
                    plain=f"The text does not say what it recommends for {quoted(matter.question)}",
                )
            if problem := disagreement(matter, found):
                return failed(problem, plain=problem)
        if is_dropped:
            return passed(
                "Nothing is marked as the recommendation, and the person has said more since the "
                "options were weighed. Their words are judged with the request."
            )
        return passed("What is recommended is what comes first when the options are weighed.")


def _may_be_dropped(ctx: CheckContext, row: ChoiceRow, texts: Sequence[str]) -> bool:
    """Whether the person may have said that they want no comparison any more. A reviewer who reads
    their words judges that (`RequestAnswered`). It never excuses a text that still compares, or
    that goes for an option which neither the weighing nor the person named. To ask "Why not Kranz?"
    is not to decide for it."""
    later = ctx.records.said_since(row.changed_at)
    if not later:
        return False
    matter = matter_of(row)
    options, winner = [each.name for each in matter.options], Weighed(matter).winner
    named = set(named_in("\n".join(texts), options))
    sentences = [one for each in later for one in _SENTENCE.findall(each.text or "")]
    theirs = named_in("\n".join(one for one in sentences if "?" not in one), options)
    return len(named) < 2 and named <= {*theirs, *([winner.name] if winner else [])}
