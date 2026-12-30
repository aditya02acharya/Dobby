"""Checks about what a person handed over: how much was read, what may be quoted, whose rules."""

import re
from typing import Any

import pytest
from sqlalchemy import select

from dobby.contract import (
    CheckStatus,
    ClaimKind,
    Effect,
    MaterialUse,
    Receipt,
    Rule,
    SourceKind,
    UseOrigin,
)
from dobby.sources.coverage import SHOWN
from dobby.sources.material_rows import MOST_RULES
from dobby.store.tables import (
    ClauseRow,
    DeliverableRow,
    FileRow,
    JobFileRow,
    MaterialPartRow,
    QuestionRow,
    ToolCallRow,
)
from tests.support import documents
from tests.support.rows import MOMENT, job_file

from .reviewer import ScriptedReviewer
from .world import World

PASSED, FAILED, COULD_NOT_RUN = CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN
OFFER = "The first offer costs 84,000 euros."


async def give(world: World, letter: str, name: str, data: bytes | str, **row: Any) -> str:
    """A file of the job. Its id, for a test that shows parts of it."""
    file = await world.services.files.intake(
        name, data if isinstance(data, bytes) else data.encode()
    )
    await world.add(job_file(world.job_id, file.id, name, letter))
    if row:
        await world.change(JobFileRow, (world.job_id, file.id), **row)
    return file.id


async def show(world: World, file_id: str, *ranges: tuple[int, int]) -> None:
    """As the engine does it once a model was sent these characters."""
    await world.services.sources.add_file(world.job_id, file_id)
    for start, end in ranges:
        await world.add(
            MaterialPartRow(
                job_id=world.job_id, file_id=file_id, start=start, end=end, how=SHOWN, at=MOMENT
            )
        )  # fmt: skip


# --- how much was read ----------------------------------------------------------------------------


async def test_a_summary_has_to_have_read_all_of_it(world: World) -> None:
    await world.job("Summarise A.", clauses=["Sums it up"])
    pages = [f"Page {n} of the long report tells of route {n} and its stops." for n in range(1, 7)]
    data = documents.pdf(*pages)
    report = await give(world, "A", "report.pdf", data)
    async with world.services.database.session() as session:
        fourth = (await session.get_one(FileRow, report)).outline[3]["start"]
    deliverable = await world.deliver("A summary of the report on routes.\n")
    await show(world, report, (0, fourth))
    check = (await world.run())["material_covered"]
    assert check.status == PASSED, "nobody promised to cover it"
    assert check.not_tried == ["Not read: pages 4 to 6 of A."]
    await world.change(DeliverableRow, deliverable, covers_file_ids=[report])
    check = (await world.run())["material_covered"]
    assert check.status == FAILED
    assert "all of A, report.pdf, and this was not read: pages 4 to 6 of A." in check.summary
    assert "Pages 1 to 3 of 6" in check.proofs[0].content
    await show(world, report, (fourth, 10_000))
    check = (await world.run())["material_covered"]
    assert (check.status, check.shows, check.not_tried) == (
        PASSED, "All 6 pages of A were read.", [],
    )  # fmt: skip


async def test_a_file_given_for_its_facts_has_to_be_opened(world: World) -> None:
    await world.job(clauses=["Compares them"])
    await world.deliver("Nothing much to say about the offers.\n")
    await give(world, "A", "first.txt", OFFER)
    background = {"use": MaterialUse.BACKGROUND, "quotable": False}
    await give(world, "B", "terms.txt", "Payment in 30 days.", **background)
    await give(world, "C", "deck.txt", "Ours", use=MaterialUse.LOOK, quotable=False)
    check = (await world.run())["material_covered"]
    assert (check.status, check.summary) == (FAILED, "Not opened: A, first.txt.")
    assert check.not_tried == ["Not read: B."], "said, and no reason to fail; a look is not read"
    await world.tool_call(
        "run_code", {"code": "print(open('supplied/first.txt').read())"}, {"exit_code": 0}
    )
    check = (await world.run())["material_covered"]
    assert (check.status, check.summary) == (PASSED, "1 of 2 files opened.")
    assert "A program opened it" in check.proofs[0].content
    assert "deck.txt" not in check.proofs[0].content, "nobody missed reading a look"


async def test_a_look_alone_leaves_nothing_to_read(world: World) -> None:
    await world.job(clauses=["Eight slides"])
    await world.deliver("Nothing much to say about the offers.\n")
    await give(world, "A", "deck.txt", "Ours", use=MaterialUse.LOOK, quotable=False)
    assert "material_covered" not in await world.run()


async def test_a_table_that_a_program_used_was_dealt_with(world: World) -> None:
    await world.job(clauses=["Totals them"])
    rows = await give(world, "A", "rows.csv", "region,sold\nnorth,4\n")
    receipt = Receipt(unit="row", total=2_000_000).model_dump(mode="json")
    await world.change(FileRow, rows, receipt=receipt)
    deliverable = await world.deliver("North sold the most of all regions.\n")
    await world.change(DeliverableRow, deliverable, covers_file_ids=[rows])
    await world.tool_call(
        "run_code", {"code": "print(open('supplied/rows.csv').read())"}, {"exit_code": 0}
    )
    assert (await world.run())["material_covered"].status == PASSED


async def test_a_job_under_the_old_rules_keeps_the_old_check(world: World) -> None:
    await world.job(clauses=["Compares them"], rules_version=1)
    await give(world, "A", "first.txt", OFFER)
    await world.deliver("Nothing much to say about the offers.\n")
    old = await world.run()
    assert old["supplied_files_read"].status == FAILED
    assert "material_covered" not in old
    await world.job(clauses=["Compares them"])
    await give(world, "A", "first.txt", OFFER)
    assert "supplied_files_read" not in await world.run()


# --- what may be quoted ---------------------------------------------------------------------------


async def test_work_that_cites_a_file_which_is_no_longer_evidence_fails_once(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    file_id = await give(world, "A", "first.txt", OFFER)
    source = await world.source(OFFER, "First", kind=SourceKind.FILE, url=None, file_id=file_id)
    claim = await world.claim("The first offer costs 84,000 euros.", source, OFFER)
    await world.deliver(f"# Price\n\nThe first offer costs 84,000 euros.[^c{claim.number}]\n")
    before = await world.run()
    assert before["citations_located"].status == PASSED
    assert "not_quoted" not in before
    use = {"use": MaterialUse.BACKGROUND, "use_origin": UseOrigin.CHOSEN, "quotable": False}
    await world.change(JobFileRow, (world.job_id, file_id), **use)
    assert "citations_located" in {key for key, _ in await world.stale()}
    after = await world.run()
    assert after["not_quoted"].status == FAILED
    assert "A is here to be known and not quoted." in after["not_quoted"].summary
    assert after["citations_located"].status == PASSED, "one fault is one gap"
    assert after["citations_support"].status == PASSED

    other = await world.source(OFFER, "The letter of the supplier")
    again = await world.claim("The first offer costs 84,000 euros.", other, OFFER)
    assert again.number == claim.number, "the same statement, now with another source"
    assert (await world.run())["not_quoted"].status == PASSED


# --- rules ----------------------------------------------------------------------------------------

RULES = [
    Rule(text="It names the supplier.", quote="The supplier has to be named.", place="line 1"),
    Rule(text="It has at most 200 words.", quote="At most 200 words.", place="line 2"),
]


@pytest.fixture
async def ruled(world: World, reviewer: ScriptedReviewer) -> World:
    """A job with a file of two rules, and a report."""
    await world.job(clauses=["Compares them"])
    rules = [rule.model_dump(mode="json") for rule in RULES]
    follow = {"use": MaterialUse.FOLLOW, "use_origin": UseOrigin.CHOSEN}
    await give(world, "B", "scheme.txt", "x", rules=rules, rules_read_at=MOMENT, **follow)
    await world.deliver("Merrin supplies the packing line for 79,500 euros.\n")
    return world


def judged(*verdicts: tuple[str, str]) -> Any:
    def judge(_: str) -> list[dict[str, Any]]:
        return [
            {"rule": number, "seen": "It was looked at.", "verdict": verdict, "quote": quote}
            for number, (verdict, quote) in enumerate(verdicts, start=1)
        ]

    return judge


async def test_all_rules_of_a_file_are_judged_in_one_question(ruled: World, reviewer) -> None:
    reviewer.rules = judged(("kept", "Merrin supplies"), ("kept", "Merrin supplies"))
    check = (await ruled.run())["rules_followed"]
    assert (check.status, check.shows) == (PASSED, "It keeps both rules of B.")
    asked = [each for each in reviewer.shown if "<rules>" in each]
    assert len(asked) == 1
    assert "The supplier has to be named." in asked[0]


async def test_a_file_with_more_rules_than_are_read_is_not_said_to_be_kept(
    ruled: World, reviewer
) -> None:
    [row] = await _all(ruled, JobFileRow)
    rules = [
        {"text": f"Rule {n}", "quote": f"Rule {n}", "place": ""} for n in range(1, MOST_RULES + 1)
    ]
    await ruled.change(JobFileRow, (ruled.job_id, row.file_id), rules=rules)
    reviewer.rules = judged(*[("kept", "Merrin supplies")] * MOST_RULES)
    check = (await ruled.run())["rules_followed"]
    assert (check.status, check.shows) == (PASSED, "It keeps the first 30 rules of B.")
    assert check.not_tried == ["Rules of B after the first 30, if it has any."]


async def test_a_broken_rule_is_named_in_its_own_words(ruled: World, reviewer) -> None:
    reviewer.rules = judged(("broken", ""), ("kept", "Merrin supplies"))
    check = (await ruled.run())["rules_followed"]
    assert check.status == FAILED
    assert "“The supplier has to be named.”" in check.summary
    assert "Broken" in check.proofs[0].content


@pytest.mark.parametrize(
    "verdicts",
    [
        [("kept", "words that are not in it"), ("kept", "Merrin supplies")],
        [("broken", "words that are not in it"), ("kept", "Merrin supplies")],
        [("kept", "Merrin supplies")],  # nothing about the second
        [("cannot_tell", ""), ("kept", "Merrin supplies")],
    ],
)
async def test_a_verdict_that_shows_nothing_is_none(ruled: World, reviewer, verdicts) -> None:
    reviewer.rules = judged(*verdicts)
    assert (await ruled.run())["rules_followed"].status == COULD_NOT_RUN


async def test_a_file_whose_rules_nobody_found_is_not_passed_over(ruled: World) -> None:
    [row] = await _all(ruled, JobFileRow)
    await ruled.change(JobFileRow, (ruled.job_id, row.file_id), rules=[])
    check = (await ruled.run())["rules_followed"]
    assert check.status == COULD_NOT_RUN
    assert "found no rule in B" in check.summary


async def _all(world: World, table: Any) -> list[Any]:
    async with world.services.database.session() as session:
        return list(await session.scalars(select(table).where(table.job_id == world.job_id)))


# --- what reviewers are told ----------------------------------------------------------------------


async def test_the_reader_hears_what_is_assumed_and_the_headline(world: World, reviewer) -> None:
    await world.job(clauses=["Compares the prices"])
    await world.add(
        QuestionRow(
            job_id=world.job_id, number=1, text="How long do they charge?", asked=True,
            why="Under 8 hours it is not possible.", assumption="Nine hours a night",
            changes=Effect.RESULT, asked_at=MOMENT,
        )
    )  # fmt: skip
    await world.deliver("The buses can be charged at the depot every night.\n")
    await world.tool_call("submit", {}, {"headline": "All 104 buses can run on time."})
    asked = await _reader(world, reviewer)
    assert "Nine hours a night Under 8 hours it is not possible." in asked
    assert "All 104 buses can run on time." in asked
    reviewer.problems = lambda _: [
        {
            "where": "All 104 buses can run on time.", "problem": "The work does not say so.",
            "fix": "Say what it says.", "must_fix": True,
        }
    ]  # fmt: skip
    [call] = await _all(world, ToolCallRow)
    await world.change(ToolCallRow, call.id, data={"headline": "All 104 buses can run on time!"})
    assert "reader_review" in {key for key, _ in await world.stale()}
    assert (await world.run())["reader_review"].status == FAILED


async def _reader(world: World, reviewer: ScriptedReviewer) -> str:
    await world.run()
    return next(each for each in reviewer.shown if re.search(r"before its reader gets it", each))


async def test_an_answer_counts_more_than_the_guess_it_replaces(world: World, reviewer) -> None:
    await world.job(clauses=["Has two pages"])
    await world.deliver("One page is all there is to say about it.\n")
    await world.run()
    [line] = await _all(world, ClauseRow)
    later = [{"command_id": "qst_1", "words": "No, one page", "suggestion": ""}]
    await world.change(ClauseRow, line.id, changed_by=later)
    assert "requirement_met" in {key for key, _ in await world.stale()}
    await world.run()
    assert any("counts more: “No, one page”" in each for each in reviewer.shown)


async def test_a_conclusion_is_judged_with_the_guess_it_rests_on(world: World, reviewer) -> None:
    await world.job(clauses=["Says when they are full"])
    await world.add(
        QuestionRow(
            job_id=world.job_id, number=2, text="How long?", asked=False, why="",
            assumption="Buses charge for nine hours", changes=Effect.RESULT, asked_at=MOMENT,
        )
    )  # fmt: skip
    claim = await world.services.evidences.claim(
        world.job_id, "The buses are full by six.", ClaimKind.INTERPRETATION, guesses=["p2"]
    )
    await world.deliver(f"The buses are full by six.[^c{claim.number}]\n")
    await world.run()
    assert any("Rests on, as given: Buses charge for nine hours" in s for s in reviewer.shown)
