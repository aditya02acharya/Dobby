"""Material that is there to be known, or for its look, supports no statement."""

from dobby.checks.context import CheckContext
from dobby.checks.records import Subject
from dobby.checks.registry import Checker, CheckResult, Watch, failed, passed
from dobby.checks.words import count, listed
from dobby.sources.quotable import why_not_quoted

from .citations import FACTUAL, named, without_barred
from .every_file import text_proof


class NotQuoted(Checker):
    """`cite` refuses such material. This finds what was cited before a person said so."""

    key = "not_quoted"
    name = "Nothing rests on material that is not evidence"
    description = "No statement cites a file that was given only to be known or for its look."
    closes_when = "each of those statements has another source, or is taken out"
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS, Watch.USES})
    since = 2

    def applies(self, subject: Subject) -> bool:
        records = subject.records
        return super().applies(subject) and (
            bool(records.barred) or any(why_not_quoted(item.row) for item in records.material)
        )

    async def run(self, ctx: CheckContext) -> CheckResult:
        barred = ctx.records.barred
        problems = [
            f"{named(claim)}: {barred[each.source_id]}."
            for claim in await ctx.claims()
            if not without_barred(claim, barred).evidence  # another passage may carry it by now
            for each in claim.evidence
        ]
        if problems:
            problems = list(dict.fromkeys(problems))
            return failed(
                f"{count(len(problems), 'statement')} cannot rest on what it cites. "
                f"First: {problems[0]}",
                text_proof("Statements", problems),
            )
        letters = [item.letter for item in ctx.records.material if why_not_quoted(item.row)]
        if not letters:
            return passed("Nothing in it rests on a file that was taken away.")
        return passed(f"Nothing in it rests on {listed(letters)}.")
