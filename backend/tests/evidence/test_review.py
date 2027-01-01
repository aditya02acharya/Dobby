"""What the reviewer is shown, and what its answers change."""

from mock_gateway.errors import GatewayError

from dobby.contract import Claim, ClaimKind, Support
from dobby.evidence.claims import QuoteIn
from dobby.evidence.review import _note
from dobby.prompts.schemas import SupportJudgement
from dobby.store.tables import JobRow
from tests.support.buses import Desk

from .conftest import ScriptedReviewer

QUOTE = "104 were in passenger service on 12 September 2026"
REPORT = "Introduction.\n\n" * 120 + "Only 104 buses carry passengers today.[^c1]"  # not prominent


async def _claim(desk: Desk, text: str = "104 buses are in service.", quote: str = QUOTE) -> Claim:
    return await desk.services.evidences.claim(
        desk.job.id,
        text,
        ClaimKind.FINDING,
        [QuoteIn(source=2, quote=quote)],
        "Trust me, I checked.",
    )


async def _verdict(desk: Desk) -> Support:
    [claim] = await desk.services.evidences.of_job(desk.job.id)
    return claim.evidence[0].support


async def test_the_claim_is_judged_as_the_deliverable_words_it(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver(REPORT)

    result = await desk.services.evidences.review(desk.job.id, reviewer_ref)

    [asked] = reviewer.supports_asked
    assert (result.judged, result.errors, result.left) == (1, 0, 0)
    assert "Only 104 buses carry passengers today." in asked
    assert "Harrow Lane" in asked  # the passage comes with its context
    assert "Trust me" not in asked  # and never with the writer's reasoning
    assert reviewer.challenges_asked == []  # neither consequential nor in doubt
    assert await _verdict(desk) is Support.SUPPORTED


async def test_only_what_changed_is_judged_again(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver(REPORT)
    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    unchanged = await desk.services.evidences.review(desk.job.id, reviewer_ref)
    await desk.deliver(REPORT.replace("Only 104", "Just 104"))
    changed = await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert unchanged.judged == 0
    assert changed.judged == 1


async def test_a_failing_reviewer_never_counts_as_support(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver(REPORT)
    reviewer.failure = GatewayError(400, "The reviewer is broken.")

    result = await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert (result.judged, result.errors) == (0, 1)
    assert await _verdict(desk) is Support.ERROR
    reviewer.failure = None
    assert (await desk.services.evidences.review(desk.job.id, reviewer_ref)).judged == 1


async def test_claims_nobody_reads_are_not_paid_for(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)

    result = await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert result.judged == result.left == 0
    assert reviewer.supports_asked == []


async def test_a_prominent_claim_is_challenged_with_the_other_sources(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver("Only 104 buses carry passengers today.[^c1]")
    reviewer.challenges = [
        {
            "claim": 1,
            "quote": "the city had taken delivery of 120 electric buses",
            "kind": "contradicts",
            "why": "It gives 120.",
        },
        {"claim": 1, "quote": "Nobody rides a bus", "kind": "contradicts", "why": "Invented."},
    ]

    result = await desk.services.evidences.review(desk.job.id, reviewer_ref)

    [conflict] = await desk.services.conflicts.of_job(desk.job.id)
    assert result.conflicts == 1  # the invented quotation is in no source and challenges nothing
    assert any("120 electric buses" in each.value for each in conflict.positions)
    assert await _verdict(desk) is Support.SUPPORTED  # another source's word is not a verdict
    async with desk.services.database.session() as session:
        job = await session.get_one(JobRow, desk.job.id)
    assert {"support_review", "sceptic"} <= job.prompt_versions.keys()


async def test_the_cited_source_speaking_against_the_claim_changes_the_verdict(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk, "The buses did cause the delay.", "The buses did not cause the delay.")
    await desk.deliver("The buses caused the delay.[^c1]")
    reviewer.challenges = [
        {
            "claim": 1,
            "quote": "The buses did not cause the delay.",
            "kind": "contradicts",
            "why": "It says the opposite.",
        }
    ]

    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert await _verdict(desk) is Support.CONTRADICTED


async def test_a_source_that_answers_another_question_says_what_it_has_instead(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver("Only 104 buses carry passengers today.[^c1]")
    reviewer.challenges = [
        {
            "claim": 1,
            "quote": "the city had taken delivery of 120 electric buses",
            "says": "120 delivered",
            "kind": "other_question",
            "why": "It counts deliveries.",
        }
    ]

    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    [conflict] = await desk.services.conflicts.of_job(desk.job.id)
    assert "answers another question than this statement" in conflict.summary
    assert conflict.positions[-1].note == "120 delivered: It counts deliveries."


async def test_the_worker_reviewing_itself_is_marked(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    async with desk.services.database.session() as session:
        job = await session.merge(desk.job)
        job.model = "another-gateway/test/reviewer:free"
    await _claim(desk)
    await desk.deliver(REPORT)

    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    [claim] = await desk.services.evidences.of_job(desk.job.id)
    assert claim.evidence[0].same_model_review


async def _only_allow(desk: Desk, models: list[str]) -> None:
    async with desk.services.database.session() as session:
        job = await session.merge(desk.job)
        job.limits = {"allowed_models": models}


async def test_a_verdict_on_older_words_does_not_outlive_them(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver(REPORT)
    await desk.services.evidences.review(desk.job.id, reviewer_ref)
    await desk.deliver(REPORT.replace("Only 104", "All 104"))
    await _only_allow(desk, ["another/model"])

    stopped = await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert stopped.stopped_by
    assert (stopped.judged, stopped.left) == (0, 1)
    assert await _verdict(desk) is Support.NOT_JUDGED


async def test_a_claim_that_was_never_challenged_is_challenged_later(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver(REPORT)
    await desk.services.evidences.review(desk.job.id, reviewer_ref)
    assert reviewer.challenges_asked == []

    await desk.services.facts.record(desk.job.id, "buses", "104", claim_number=1)
    again = await desk.services.evidences.review(desk.job.id, reviewer_ref)
    asked = len(reviewer.challenges_asked)
    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert again.judged == 0  # the verdict on these words stands
    assert asked == len(reviewer.challenges_asked) > 0  # and once is enough


async def test_a_file_without_full_stops_is_not_sent_whole(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    await _claim(desk)
    await desk.deliver("depot,buses\n" * 2_000 + "in service,104[^c1]\n", "fleet.csv")

    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    [asked] = reviewer.supports_asked
    assert "in service,104" in asked
    assert asked.count("depot,buses") < 200


def test_the_two_halves_of_a_note_are_two_sentences() -> None:
    said = SupportJudgement(missing="„ca.“ fehlt", verdict="overstated", narrower="Etwa 25 %.")
    assert _note(said) == "„ca.“ fehlt. The passage does support: “Etwa 25 %.”"


async def test_a_claim_behind_this_one_is_not_shown_as_a_passage(
    desk: Desk, reviewer: ScriptedReviewer, reviewer_ref: str
) -> None:
    first = await _claim(desk)
    await desk.services.evidences.claim(
        desk.job.id,
        "Most buses are in service.",
        ClaimKind.FINDING,
        [QuoteIn(source=2, quote=QUOTE)],
        inputs=[first.number],
    )
    await desk.deliver("104 buses are in service.[^c1] Most buses are in service.[^c2]\n")

    await desk.services.evidences.review(desk.job.id, reviewer_ref)

    assert any(
        "- Recorded claim it follows from: 104 buses are in service." in asked
        for asked in reviewer.supports_asked
    )
