"""Claims and their passages, as far as code can tell whether they are right."""

import asyncio
import re
from collections import defaultdict
from collections.abc import Mapping

from dobby.checks.context import CheckContext
from dobby.checks.nature import WITHOUT_WORDS
from dobby.checks.registry import Checker, CheckResult, Watch, failed, passed
from dobby.checks.words import count, ended, every, quoted
from dobby.contract import Claim, ClaimKind, DeliverableKind, Located, SourceKind
from dobby.evidence.guards import figure_warnings
from dobby.evidence.locate import SearchableText, locate
from dobby.evidence.marks import statements

from .every_file import text_proof
from .shown_data import NotedData, noted_data, strangers

FACTUAL = frozenset(DeliverableKind) - WITHOUT_WORDS
_ON_ITS_OWN = frozenset({ClaimKind.FINDING, ClaimKind.ESTIMATE})  # these need a passage
_FOUND = frozenset({Located.EXACT, Located.NORMALISED})
_WORKING = "The working does not add up"
_HARD = ("Number differs", "Unit differs", "Date differs", _WORKING)


def named(claim: Claim) -> str:
    """As the page calls it. A person reads this too, and nobody but a model knows "[^c2]"."""
    return f"Statement {claim.number}, {quoted(claim.text, most=100)}"


def without_barred(claim: Claim, barred: Mapping[str, str]) -> Claim:
    """Without the passages of material that may not be quoted, which `not_quoted` is about."""
    kept = [each for each in claim.evidence if each.source_id not in barred]
    return (
        claim if len(kept) == len(claim.evidence) else claim.model_copy(update={"evidence": kept})
    )


class CitationsLocated(Checker):
    key = "citations_located"
    name = "Every citation can be found"
    description = "Each cited passage occurs, word for word, in a source that was opened."
    closes_when = "every claim has a passage that is really in its source"
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS, Watch.SOURCES})

    async def run(self, ctx: CheckContext) -> CheckResult:
        claims = [c for c in await ctx.claims() if c.number not in ctx.records.weighed]
        barred = ctx.records.barred
        problems = [
            f"{named(claim)}: {why}" for claim in claims if (why := self._why_not(claim, barred))
        ]
        first = next((claim for claim in claims if self._why_not(claim, barred)), None)
        used = {each.source_id for claim in claims for each in claim.evidence}
        problems += [
            f"Source {source.number} has no link or file to open."
            for source in ctx.records.sources
            if source.id in used and not _can_be_opened(source.kind, source.url, source.file_id)
        ]
        if problems:
            return failed(
                f"{count(len(problems), 'citation')} cannot be relied on. First: {problems[0]}",
                text_proof("Citations", problems),
                plain=_nowhere(first) if first else problems[0],
            )
        if not claims:
            return passed("It cites nothing, so there is no passage to find.")
        undated = [s for s in ctx.records.sources if s.id in used and s.published_at is None]
        gives = "gives" if len(undated) == 1 else "give"
        note = f" {count(len(undated), 'source')} {gives} no date." if undated else ""
        lead = every(len(claims), "cited claim", one="leads", many="lead")
        return passed(f"{lead} to a passage.{note}")

    @staticmethod
    def _why_not(claim: Claim, barred: Mapping[str, str]) -> str:
        if claim.kind == ClaimKind.UNKNOWN:
            return ""
        if claim.evidence:
            claim = without_barred(claim, barred)
            if not claim.evidence:
                return ""
        if not claim.evidence:
            if claim.kind in _ON_ITS_OWN:
                return "no passage is given."
            return "" if claim.inputs or claim.guesses else "nothing says what it follows from."
        worst = [each for each in claim.evidence if each.located not in _FOUND]
        if not worst:
            return ""
        if worst[0].located == Located.NEAR:
            return f"the source has similar words, not these: {quoted(worst[0].quote, most=100)}"
        return f"the source does not contain {quoted(worst[0].quote, most=100)}"


def _nowhere(claim: Claim) -> str:
    said = quoted(claim.text, most=100)
    if not claim.evidence:
        return f"Nothing shows where this comes from: {said}"
    return f"The source does not have the words that this rests on: {said}"


def _can_be_opened(kind: SourceKind, url: str | None, file_id: str | None) -> bool:
    return bool(url or file_id) or kind in {SourceKind.TOOL, SourceKind.PERSON}


class FiguresMatchSources(Checker):
    key = "figures_match_sources"
    name = "Cited figures match"
    description = (
        "Numbers, units and dates in the text are the ones in the passages they cite, those in "
        "charts and tables come from the sources under them, and calculations add up."
    )
    closes_when = "each cited figure is the one its source gives"
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS})

    async def run(self, ctx: CheckContext) -> CheckResult:
        claims = await ctx.claims()
        problems, plain = [], ""
        for claim in claims:
            passages = [warning for each in claim.evidence for warning in each.warnings]
            problems += [
                f"{named(claim)}: {warning}"
                for warning in dict.fromkeys([*claim.warnings, *passages])
                if warning.startswith(_HARD)
            ]
            if problems and not plain:
                plain = _differs(claim, problems[0])
        by_number = {each.number: each for each in claims}
        text = await ctx.text()
        problems += _text_against_claims(text, by_number)
        for block in noted_data(text):
            behind = await self._behind_note(ctx, block, by_number)
            problems += await asyncio.to_thread(strangers, block, behind, text)
        if problems:
            return failed(problems[0], text_proof("Differences", problems), plain=plain)
        return passed("Every cited figure and date is in the passage it cites.")

    @staticmethod
    async def _behind_note(ctx: CheckContext, block: NotedData, claims: dict[int, Claim]) -> str:
        """All that a chart or table with this source note can have its numbers from."""
        numbers = [n for n in block.claim_numbers if n in claims]
        for number in numbers:  # grows while it is read
            numbers += [n for n in claims[number].inputs if n in claims and n not in numbers]
        cited = [claims[number] for number in numbers]
        source_ids = {each.source_id for claim in cited for each in claim.evidence}
        sources = [source for source in ctx.records.sources if source.id in source_ids]
        return "\n".join(
            [
                *(f"{claim.text}\n{claim.working}" for claim in cited),
                *[await ctx.source_text(source) for source in sources],
            ]
        )


def _differs(claim: Claim, problem: str) -> str:
    said = quoted(claim.text, most=100)
    if _WORKING in problem:
        return f"The sum behind this does not add up: {said}"
    return f"The source gives another figure or date than this: {said}"


def _text_against_claims(text: str, claims: dict[int, Claim]) -> list[str]:
    """What the deliverable says beside a marker, against the claim it points to.

    A claim can be sound and the sentence in front of its marker still give another number.
    """
    behind: dict[tuple[int, int], list[Claim]] = defaultdict(list)
    words = {}
    for each in statements(text):
        if each.claim_number in claims:
            behind[each.start, each.end].append(claims[each.claim_number])
            words[each.start, each.end] = each.words
    problems = []
    for place, cited in behind.items():
        known = [
            part
            for claim in cited
            for part in (claim.text, claim.working, *(each.quote for each in claim.evidence))
            if part
        ]
        numbers = " and ".join(str(claim.number) for claim in cited)
        problems += [
            f"{quoted(words[place], most=100)}, cited as statement {numbers}: {warning}"
            for warning in figure_warnings(words[place], known)
            if warning.startswith(_HARD)
        ]
    return problems


class QuotationsExact(Checker):
    key = "quotations_exact"
    name = "Quotations are exact"
    description = "Words in quotation marks beside a citation are the words of that source."
    closes_when = "each quotation repeats its source word for word"
    kinds = FACTUAL
    watches = frozenset({Watch.FILE, Watch.CLAIMS, Watch.SOURCES})

    _QUOTATION = re.compile(r"[“\"„«]([^”\"“»\n]{20,600})[”\"“»]")

    async def run(self, ctx: CheckContext) -> CheckResult:
        claims = {claim.number: claim for claim in await ctx.claims()}
        cited: dict[str, set[str]] = defaultdict(set)  # quotation to the sources beside it
        for each in statements(await ctx.text()):
            claim = claims.get(each.claim_number)
            for quotation in self._QUOTATION.findall(each.words) if claim else ():
                if claim and len(quotation.split()) >= 5:
                    cited[quotation] |= {evidence.source_id for evidence in claim.evidence}
        wrong = []
        for quotation, source_ids in cited.items():
            texts = [
                SearchableText(await ctx.source_text(source))
                for source in ctx.records.sources
                if source.id in source_ids
            ]
            if not any(locate(text, quotation).located in _FOUND for text in texts):
                wrong.append(quotation)
        if wrong:
            return failed(
                ended(f"The cited source does not say {quoted(wrong[0])}"),
                text_proof("Quotations", wrong),
                plain=f"These are not the words of the source: {quoted(wrong[0], most=100)}",
            )
        if not cited:
            return passed("It quotes no source word for word.")
        return passed(f"{count(len(cited), 'quotation')} compared with the source, word for word.")
