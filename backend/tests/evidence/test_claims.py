"""Recording claims against a real database."""

import asyncio

import pytest

from dobby.contract import ClaimKind, ConflictPosition, Located, Support
from dobby.core.errors import DobbyError, Invalid, NotFound
from dobby.evidence.claims import QuoteIn
from dobby.evidence.records import ClaimRecord, as_contract
from dobby.store.tables import ClaimRow, EvidenceRow
from tests.support.buses import AUDIT, Desk
from tests.support.rows import MOMENT

IN_SERVICE = "104 were in passenger service on 12 September 2026"


async def test_a_quote_is_stored_with_its_place(desk: Desk) -> None:
    claim = await desk.services.evidences.claim(
        desk.job.id,
        "104 buses are in service.",
        ClaimKind.FINDING,
        [QuoteIn(source=2, quote=IN_SERVICE)],
    )

    [evidence] = claim.evidence
    assert evidence.located is Located.EXACT
    assert AUDIT[evidence.start : evidence.end] == IN_SERVICE
    assert evidence.before.endswith("Of the 120 buses delivered, ")
    assert evidence.support is Support.NOT_JUDGED
    assert claim.number == 1
    assert claim.warnings == evidence.warnings == []


async def test_a_quote_in_another_source_is_reported_there(desk: Desk) -> None:
    claim = await desk.services.evidences.claim(
        desk.job.id,
        "104 buses are in service.",
        ClaimKind.FINDING,
        [QuoteIn(source=1, quote=IN_SERVICE)],
    )

    [evidence] = claim.evidence
    assert evidence.located is Located.NOT_FOUND
    assert any("source 2" in warning for warning in evidence.warnings)


async def test_a_loose_match_cannot_hide_another_number(desk: Desk) -> None:
    quote = "Of the 120 buses delivered, 114 were in passenger service on 12 September 2026."
    claim = await desk.services.evidences.claim(
        desk.job.id,
        "114 buses are in service.",
        ClaimKind.FINDING,
        [QuoteIn(source=2, quote=quote)],
    )

    [evidence] = claim.evidence
    assert evidence.located is Located.NEAR
    assert any("%" in warning for warning in evidence.warnings)  # how alike the passages are
    assert any("114" in warning for warning in evidence.warnings)
    assert any("114" in warning for warning in claim.warnings)


async def test_the_same_claim_twice_is_one_claim_with_both_passages(desk: Desk) -> None:
    evidences, job = desk.services.evidences, desk.job.id
    delivered = QuoteIn(source=1, quote="taken delivery of 120 electric buses")
    also = QuoteIn(source=2, quote="Of the 120 buses delivered")

    first, second = await asyncio.gather(
        evidences.claim(job, "120 buses were delivered.", ClaimKind.FINDING, [delivered]),
        evidences.claim(job, "120 buses were  delivered.", ClaimKind.FINDING, [also]),
    )

    assert first.number == second.number == 1
    [claim] = await evidences.of_job(job)
    assert len(claim.evidence) == 2


async def test_a_corrected_quote_replaces_the_failed_one(desk: Desk) -> None:
    evidences, job = desk.services.evidences, desk.job.id
    text = "104 buses are in service."
    await evidences.claim(
        job, text, ClaimKind.FINDING, [QuoteIn(source=2, quote="Nobody knows it")]
    )

    claim = await evidences.claim(
        job, text, ClaimKind.FINDING, [QuoteIn(source=2, quote=IN_SERVICE)]
    )

    assert [each.located for each in claim.evidence] == [Located.EXACT]


async def test_a_calculation_carries_its_working_and_inputs(desk: Desk) -> None:
    evidences, job = desk.services.evidences, desk.job.id
    await evidences.claim(
        job,
        "120 were delivered.",
        ClaimKind.FINDING,
        [QuoteIn(source=1, quote="delivery of 120 electric buses")],
    )
    await evidences.claim(
        job, "104 are in service.", ClaimKind.FINDING, [QuoteIn(source=2, quote=IN_SERVICE)]
    )

    right = await evidences.claim(
        job,
        "86.7 % are in service.",
        ClaimKind.CALCULATION,
        working="104 / 120 = 86.7 %",
        inputs=[1, 2],
    )
    wrong = await evidences.claim(
        job,
        "88.7 % are in service.",
        ClaimKind.CALCULATION,
        working="104 / 120 = 88.7 %",
        inputs=[1, 2],
    )

    assert right.inputs == [1, 2]
    assert right.warnings == []
    assert any("86" in warning for warning in wrong.warnings)
    dated = await evidences.claim(
        job,
        "In May 2026, 86.7 % were in service.",
        ClaimKind.CALCULATION,
        working="104 / 120 = 86.7 %",
        inputs=[1, 2],
    )
    assert any("the claim has May 2026" in warning for warning in dated.warnings)


@pytest.mark.parametrize(
    ("kind", "quotes", "working"),
    [
        (ClaimKind.FINDING, [], ""),
        (ClaimKind.CALCULATION, [], ""),
    ],
)
async def test_a_claim_without_a_basis_is_refused(
    desk: Desk, kind: ClaimKind, quotes: list[QuoteIn], working: str
) -> None:
    with pytest.raises(Invalid):
        await desk.services.evidences.claim(desk.job.id, "It works.", kind, quotes, working)


async def test_an_unknown_source_is_refused(desk: Desk) -> None:
    with pytest.raises(DobbyError, match="7"):
        await desk.services.evidences.claim(
            desk.job.id, "It works.", ClaimKind.FINDING, [QuoteIn(source=7, quote="It works")]
        )


async def test_a_conflict_keeps_every_position_after_it_is_resolved(desk: Desk) -> None:
    conflicts = desk.services.conflicts
    positions = [ConflictPosition(value="120"), ConflictPosition(value="104")]

    found = await conflicts.record(
        desk.job.id, "How many buses run", positions, by="agent", effect="The share"
    )
    resolved = await conflicts.resolve(
        desk.job.id, found.id, "104 is what passengers can use.", "agent"
    )

    said = (resolved.resolution, resolved.settled_by)
    assert said == ("104 is what passengers can use.", "agent")
    assert [each.value for each in resolved.positions] == ["120", "104"]
    with pytest.raises(Invalid):
        await conflicts.record(desk.job.id, "One side only", positions[:1], by="agent")
    with pytest.raises(NotFound):
        await conflicts.resolve(desk.job.id, "cfl_unknown", "x", "agent")


async def test_citations_of_the_current_version(desk: Desk) -> None:
    await desk.services.evidences.claim(
        desk.job.id, "104 are in service.", ClaimKind.FINDING, [QuoteIn(source=2, quote=IN_SERVICE)]
    )
    await desk.services.evidences.claim(
        desk.job.id,
        "120 came.",
        ClaimKind.FINDING,
        [QuoteIn(source=2, quote="Of the 120 buses delivered")],
    )
    deliverable = await desk.deliver("104 buses are in service.[^c1] It cost 9 million euros.[^c5]")

    report = (await desk.services.evidences.citations(desk.job.id))[deliverable]

    assert report.orphans == [5]
    assert report.unused == [2]


async def test_a_decided_conflict_opens_again_when_the_positions_change(desk: Desk) -> None:
    conflicts, job = desk.services.conflicts, desk.job.id
    sides = [ConflictPosition(value="120"), ConflictPosition(value="104")]
    first = await conflicts.record(job, "How many buses", sides, by="agent")
    await conflicts.resolve(job, first.id, "Follow the audit.", "Ann")

    same = await conflicts.record(job, "How many buses", sides, by="agent")
    other = await conflicts.record(
        job, "How many buses", [*sides, ConflictPosition(value="99")], by="agent"
    )

    assert (same.resolved, same.settled_by) == (True, "Ann")
    assert (other.resolved, other.settled_by) == (False, "")


async def test_the_same_quote_given_twice_is_one_passage(desk: Desk) -> None:
    quote = QuoteIn(source=2, quote="104 were in passenger service")

    claim = await desk.services.evidences.claim(
        desk.job.id, "104 buses run.", ClaimKind.FINDING, [quote, quote]
    )

    assert len(claim.evidence) == 1


def test_what_stands_around_a_passage_is_shown_in_whole_sentences() -> None:
    row = EvidenceRow(
        claim_id="clm_1",
        source_id="src_1",
        quote="Harrow Lane ran 41 buses",
        located=Located.EXACT,
        start=900,
        end=924,
        before="ived late. The audit took a week.\n\n## Buses in service\n\nIn September ",
        after=" and parked 16. Elm Street ran 63.\n\n### Costs\n\nThe depots cost ab",
    )
    claim = ClaimRow(
        id="clm_1", job_id="job_1", number=1, text="x", kind=ClaimKind.FINDING, created_at=MOMENT
    )
    [shown] = as_contract([ClaimRecord(claim, [row])])[0].evidence
    assert shown.before == "The audit took a week.\n\nBuses in service\n\nIn September "
    assert shown.after == " and parked 16. Elm Street ran 63.\n\nCosts"
