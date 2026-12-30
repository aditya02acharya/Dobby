"""Why a statement says what it says."""

from collections import Counter
from collections.abc import Iterator, Sequence

from dobby.checks.words import count, ended
from dobby.contract import CheckStatus, ClaimKind, Effect, Located, Support, Why, WhyRest
from dobby.evidence.marks import without_markers
from dobby.evidence.records import ClaimRecord, claims_behind
from dobby.store.tables import ClaimRow, EvidenceRow

from .sheet import IF_WRONG, Sheet
from .words import rest_on

_FOUND = frozenset({Located.EXACT, Located.NORMALISED})
_OWN = frozenset({ClaimKind.CALCULATION, ClaimKind.ESTIMATE, ClaimKind.INTERPRETATION})
_VERDICTS = {
    Support.SUPPORTED: "the source supports it",
    Support.PARTIAL: "the source supports only part of it",
    Support.OVERSTATED: "it says more than the source",
    Support.INSUFFICIENT: "the source does not show it",
    Support.CONTRADICTED: "the source contradicts it",
    Support.ERROR: "it could not be judged",
}


async def statement(sheet: Sheet, number: int) -> Why | None:
    claim = next((each for each in sheet.records.claims if each.number == number), None)
    if claim is None:
        return None
    noted = await sheet.moment("claim.added", "claim_id", claim.id)
    passages = sheet.records.evidence.get(claim.id, ())
    assumed = _assumed(sheet, claim)
    effects = [each.changes for ref in assumed if (each := sheet.guess(ref))]
    return Why(
        title=claim.text,
        by=await sheet.dobby(claim.strand_id, noted.seq if noted else None),
        at=claim.created_at,
        event_seq=noted.seq if noted else None,
        rests_on=[*_rests(sheet, claim, passages, assumed)],
        checked=" ".join(_checked(sheet, claim, passages, unconfirmed=bool(effects))) or "No.",
        if_wrong=IF_WRONG[min(effects, key=list(Effect).index)] if effects else "",
        open_ref=passages[0].source_id if len(passages) == 1 else "",
    )


def _assumed(sheet: Sheet, claim: ClaimRow) -> list[str]:
    """What it rests on that somebody may only have assumed, also through other statements."""
    every = [ClaimRecord(each, []) for each in sheet.records.claims]
    behind = {claim.number} | claims_behind(every, {claim.number})
    named = (ref for each in sheet.records.claims if each.number in behind for ref in each.guesses)
    return list(dict.fromkeys(named))


def _rests(
    sheet: Sheet, claim: ClaimRow, passages: Sequence[EvidenceRow], assumed: Sequence[str]
) -> Iterator[WhyRest]:
    for each in passages:
        yield WhyRest(text=each.quote, source_id=each.source_id, evidence_id=each.id)
    if claim.working:
        yield WhyRest(text=claim.working)
    for each in sheet.records.claims:
        if each.id in claim.input_ids:
            yield WhyRest(text=each.text, ref=f"c{each.number}")
    yield from (rest for ref in claim.guesses if (rest := rest_on(sheet, ref)))
    if not assumed and claim.kind in _OWN and sheet.guesses:
        yield WhyRest(text="Dobby's assumptions are listed under the result.")
    elif not (passages or claim.working or claim.input_ids or claim.guesses):
        yield WhyRest(text="Nothing was recorded.")


def _checked(
    sheet: Sheet, claim: ClaimRow, passages: Sequence[EvidenceRow], *, unconfirmed: bool
) -> Iterator[str]:
    """What was checked of it, by whom and with what result, and then what was not."""
    if passages:
        missing = sum(each.located not in _FOUND for each in passages)
        found = f"{count(missing, 'passage')} not found." if missing else "found, word for word."
        yield f"The words in the source, by a program: {found}"
        yield from _judged(sheet, passages)
    elif claim.kind in _OWN:
        yield from _worked_out_again(sheet, claim)
        yield from _follows(sheet, claim)
    if unconfirmed:
        yield "Not what Dobby assumed: nobody has confirmed it."


def _judged(sheet: Sheet, passages: Sequence[EvidenceRow]) -> Iterator[str]:
    verdicts = Counter(
        (each.reviewer, each.same_model_review, each.support)
        for each in passages
        if each.support != Support.NOT_JUDGED
    )
    for (reviewer, same, support), number in verdicts.items():
        of = f" ({number} of {len(passages)} passages)" if number < len(passages) else ""
        yield f"What they say, by {sheet.reviewer(reviewer, same=same)}: {_VERDICTS[support]}{of}."
    if not verdicts:
        yield "Not whether they support it."


def _worked_out_again(sheet: Sheet, claim: ClaimRow) -> Iterator[str]:
    """`totals_recomputed` compares some of the figures. Its record names those it had."""
    words = without_markers(claim.text)
    for check in sheet.checks:
        if check.deliverable_id not in claim.deliverable_ids or check.status == CheckStatus.STALE:
            continue
        for line in (text for proof in check.proofs for text in proof.content.splitlines()):
            question, _, compared = line.rpartition(": ")
            stated, _, found = compared.rpartition(" / ")
            if "___" not in question or question.replace("___", stated, 1) != words:
                continue
            by = sheet.reviewer(check.reviewer, same=check.same_model_review)
            same = check.status == CheckStatus.PASSED and found != "no result"
            result = "the same" if same else found
            yield f"The figure, by a second program that {by} wrote: {result}."
            return


def _follows(sheet: Sheet, claim: ClaimRow) -> Iterator[str]:
    """`conclusions_follow` judges all of a file together, and says so when one fails."""
    of_these = {each.id for each in sheet.records.checks if each.runner == "conclusions_follow"}
    for check in sheet.checks:
        if check.id in of_these and check.deliverable_id in claim.deliverable_ids:
            by = sheet.reviewer(check.reviewer, same=check.same_model_review)
            if check.status == CheckStatus.PASSED:
                yield f"That it follows from this, by {by}: yes."
            elif check.status in (CheckStatus.FAILED, CheckStatus.WAIVED):
                found = ended(check.summary)
                yield f"Whether the conclusions of the file follow, by {by}: not all. {found}"
