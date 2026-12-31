"""Confidence given as a number that nothing stands behind."""

import asyncio
import re

from dobby.checks.context import CheckContext
from dobby.checks.nature import PROGRAMS
from dobby.checks.opening import suffix
from dobby.checks.registry import Checker, CheckResult, Watch, failed, passed
from dobby.checks.words import count, quoted
from dobby.evidence.marks import MARKER
from dobby.evidence.sentences import blocks, sentences, without_code

from .citations import FACTUAL
from .every_file import text_proof

_PERCENT = r"\d{1,3}(?:[.,]\d+)?\s?(?:%|per\s?cent\b)"
_SURE = r"(?:confiden\w+|certain\w*|sure|likel\w+|probab\w+|chance|odds)"
_HOW_SURE = r"(?:confidence|certainty|likelihood|probability|chance|odds)"
# In this order: a percentage before the word (87% confident), right after it (confidence: 92%),
# and after a few words that say of what (the probability of a recall is about 12%).
_CONFIDENCE = re.compile(
    rf"{_PERCENT}\s+(?:(?!(?:and|or|but)\b)\w+\s+)?{_SURE}"
    rf"|\b{_SURE}\s*[:=]?\s*{_PERCENT}"
    rf"|\b{_HOW_SURE}\b(?:\s+[\w'-]+){{0,5}}?\s+(?:is|of|at|was|about|around|roughly)\s+{_PERCENT}",
    re.IGNORECASE,
)
# A term of statistics that says how something was measured, not how sure the writer feels.
_MEASURED = re.compile(r"confidence\s+(?:interval|level|band|limit)s?", re.IGNORECASE)


def unfounded_confidence(text: str) -> list[str]:
    """Sentences that put a percentage on how sure something is and cite nothing for it."""
    visible = without_code(text)
    found = []
    for block in blocks(visible):
        for start, end in sentences(visible, block.start, block.end):
            sentence = visible[start:end]
            if MARKER.search(sentence) or not _CONFIDENCE.search(_MEASURED.sub("", sentence)):
                continue
            found.append(" ".join(sentence.split()))
    return found


class ConfidenceHasABasis(Checker):
    key = "confidence_has_basis"
    name = "No confidence figure without a basis"
    description = (
        "A percentage of confidence or likelihood appears only where a source or a calculation "
        "is cited for it."
    )
    closes_when = "each such figure cites what it rests on, or is said in words instead"
    kinds = FACTUAL
    watches = frozenset({Watch.FILE})

    async def run(self, ctx: CheckContext) -> CheckResult:
        if suffix(ctx.deliverable.filename) in PROGRAMS:
            return passed("It is a program, and makes no statement of its own.")
        lines = await asyncio.to_thread(unfounded_confidence, await ctx.text())
        if not lines:
            return passed("It puts no number on how sure it is without citing a basis.")
        return failed(
            f"{count(len(lines), 'sentence')} put a percentage on how sure something is, and "
            f"nothing is cited for it. First: {quoted(lines[0])}",
            text_proof("Sentences", lines),
            plain=f"Nothing shows how it knows this: {quoted(lines[0], most=120)}",
        )
