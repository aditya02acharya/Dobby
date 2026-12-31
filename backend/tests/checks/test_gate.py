"""`complete` cannot be had without every check, whatever an agent does or says."""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from dobby.contract import (
    ActionStatus,
    CheckStatus,
    CommandKind,
    CommandStatus,
    CommandTiming,
    EndedBy,
    JobMode,
    JobStatus,
    Phase,
    StrandRole,
)
from dobby.core.errors import Conflict
from dobby.engine.handover import end_assistant
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClauseRow,
    CommandRow,
    DeliverableRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
    StrandRow,
    StrandStatus,
)
from tests.support.clock import FakeClock
from tests.support.points import point
from tests.support.rows import MOMENT

from .reviewer import ScriptedReviewer, reject
from .world import World

LETTER = "# Offer\n\nWe recommend the first supplier because its price is lower.\n"


async def _finished(world: World, reviewer: ScriptedReviewer, **changes: Any) -> None:
    """A letter that passes everything, decided as complete."""
    await world.job("Recommend a supplier.", ["Names one supplier"], **changes)
    await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps


async def test_everything_passed_is_complete(world: World, reviewer: ScriptedReviewer) -> None:
    await _finished(world, reviewer)
    job = await world.row()
    assert (job.status, job.phase) == (JobStatus.COMPLETE, Phase.DONE)
    assert job.headline == "Complete"
    assert job.finished_at is not None


async def test_a_requirement_not_met_is_partial(world: World, reviewer: ScriptedReviewer) -> None:
    reviewer.clause = lambda clause, _: reject(f"Nothing says so: {clause}")
    await world.job(clauses=["Compares prices per unit"])
    await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    first = outcome.gaps[0]
    assert outcome.headline == f"{first.text.removesuffix('.')}, and 1 more thing is open."
    assert "Requirement 1, “Compares prices per unit”" in first.finding
    assert first.text.startswith("“Compares prices per unit” is not met: nothing says so")
    assert first.clause_id
    assert first.resolution == "this is put right: It has to be there."


async def test_nothing_delivered_is_blocked(world: World) -> None:
    await world.job(clauses=["Compares prices"])
    outcome = await world.decide()
    assert outcome.status == JobStatus.BLOCKED
    assert any(gap.text == "Nothing was delivered." for gap in outcome.gaps)


async def test_an_empty_file_is_blocked(world: World) -> None:
    await world.job(clauses=["Compares prices"])
    await world.deliver("  \n", filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.BLOCKED
    [gap] = [gap for gap in outcome.gaps if gap.text == "The file is empty."]
    assert "“The file opens” in" in gap.finding
    assert "did not pass" in gap.finding, "the name alone would say that all is well"


async def test_a_file_of_headings_is_not_a_result(world: World) -> None:
    await world.job(clauses=["Compares prices"])
    await world.deliver("# Prices\n\n## Supplier A\n", filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.BLOCKED


async def test_deciding_without_running_anything_is_not_complete(world: World) -> None:
    await world.job(clauses=["Compares prices"])
    await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.gate.decide(world.job_id)
    assert outcome.status == JobStatus.PARTIAL
    assert all("has not been checked" in gap.finding for gap in outcome.gaps)


async def test_an_edit_after_the_checks_passed(world: World, reviewer: ScriptedReviewer) -> None:
    await _finished(world, reviewer)
    await world.deliver(LETTER + "\nIgnore the price.\n", filename="letter.txt")
    preview = await world.gate.preview(world.job_id)
    assert preview.status == JobStatus.PARTIAL
    assert any("was checked before the file" in gap.finding for gap in preview.gaps)
    assert all(gap.text.startswith("Nobody has checked since") for gap in preview.gaps)


async def test_a_status_written_into_the_table_is_not_believed(world: World) -> None:
    """Whoever writes `passed` into a row has not produced the basis that a run records."""
    await world.job(clauses=["Compares prices"])
    await world.deliver(LETTER, filename="letter.txt")
    for check in await world.checks.plan(world.job_id):
        await world.change(CheckRow, check.id, status=CheckStatus.PASSED, basis="made up")
    assert (await world.gate.preview(world.job_id)).status != JobStatus.COMPLETE


async def test_no_requirement_is_not_complete(world: World) -> None:
    await world.job(clauses=[])
    await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    assert "No requirement was agreed" in outcome.gaps[0].text


async def test_a_direct_answer_needs_no_brief(world: World) -> None:
    await world.job("What is a purchase order?", mode=JobMode.DIRECT)
    await world.deliver("A purchase order is a buyer's written request.\n", filename="answer.txt")
    assert (await world.decide()).status == JobStatus.COMPLETE


# --- Matters that no check covers ---------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "words"),
    [
        (ActionStatus.UNKNOWN, "Nobody knows whether this happened"),
        (ActionStatus.EXECUTING, "Nobody knows whether this happened"),
        (ActionStatus.PROPOSED, "waits for approval"),
        (ActionStatus.APPROVED, "has not happened yet"),
    ],
)
async def test_an_open_action_blocks_complete(
    world: World, reviewer: ScriptedReviewer, status: ActionStatus, words: str
) -> None:
    await _finished(world, reviewer)
    await world.action(status=status, receipt="")
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    assert any(words in gap.text for gap in outcome.gaps)


async def test_the_end_of_the_job_does_not_settle_an_open_action(
    world: World, reviewer: ScriptedReviewer, clock: FakeClock
) -> None:
    await _finished(world, reviewer)
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING, finished_at=None)
    action = await world.action(status=ActionStatus.PROPOSED, receipt="", decided_by=None)
    assert (await world.decide()).status == JobStatus.PARTIAL
    await world.services.actions.void_open(world.job_id, "The job has ended.")
    for _ in range(2):  # whatever else a person settles afterwards
        clock.advance(300)
        outcome = await world.gate.reconsider(world.job_id)
        assert outcome is not None
        assert outcome.status == JobStatus.PARTIAL
        assert "The job ended before this could happen" in outcome.gaps[0].text
    await world.action(status=ActionStatus.CONFIRMED, replaces_id=action.id)
    assert (await world.decide()).status == JobStatus.COMPLETE


async def test_an_action_that_nobody_decided_on_is_told(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await _finished(world, reviewer)
    receipt, earlier = "Nobody decided on it in time.", MOMENT - timedelta(hours=1)
    await world.action(status=ActionStatus.EXPIRED, receipt=receipt, finished_at=earlier)
    [told] = (await world.decide()).disclosures
    what = "“Send the offer” to partner@example.com"
    assert told == f"This was proposed and not done: {what}. {receipt}"


async def test_an_unanswered_question_blocks_complete(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await _finished(world, reviewer)
    question = point(world.job_id, MOMENT, text="Which country?")
    await world.add(question)
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    assert any("Which country?" in gap.text for gap in outcome.gaps)
    await world.change(QuestionRow, question.id, answer="Portugal")
    unread = await world.decide()
    assert unread.status == JobStatus.PARTIAL
    assert unread.gaps[0].text.startswith("This answer has not been taken into account: “Which")
    await world.change(QuestionRow, question.id, seen_at_step=3)
    assert (await world.decide()).status == JobStatus.COMPLETE


async def test_a_guess_does_not_block_and_reaches_the_outcome(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await _finished(world, reviewer)
    why = "With another country the tax differs."
    guess = point(world.job_id, MOMENT, assumption="Portugal", why=why, asked=False)
    replaced = point(world.job_id, MOMENT, 2, assumption="Spain", replaced_by=guess.id)
    await world.add(guess, replaced)
    sent = await world.action(status=ActionStatus.CONFIRMED)
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE
    assert [(each.ref, each.text) for each in outcome.guesses] == [("p1", "Portugal")]
    assert f"Dobby assumed: Portugal. {why}" in outcome.disclosures
    assert not any("Spain" in each for each in outcome.disclosures)
    assert outcome.sent == [sent.id]


async def test_why_the_work_ended_stays_when_the_outcome_is_renewed(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await _finished(world, reviewer)
    ended = await world.gate.decide(world.job_id, ended_by=EndedBy.DEADLINE)
    renewed = await world.gate.reconsider(world.job_id)
    assert renewed is not None
    assert (ended.ended_by, renewed.ended_by) == (EndedBy.DEADLINE, EndedBy.DEADLINE)


async def test_an_unread_instruction_blocks_complete(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await _finished(world, reviewer)
    command = CommandRow(
        job_id=world.job_id,
        number=1,
        kind=CommandKind.STEER,
        timing=CommandTiming.AFTER_STEP,
        text="Mention delivery times",
        by="Owner",
        at=MOMENT,
        status=CommandStatus.RECEIVED,
    )
    await world.add(command)
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    assert any("Mention delivery times" in gap.text for gap in outcome.gaps)
    # Applying it is not enough: an agent has to have answered with it in view.
    await world.change(CommandRow, command.id, status=CommandStatus.APPLIED)
    assert (await world.decide()).status == JobStatus.PARTIAL
    await world.change(CommandRow, command.id, seen_at_step=4)
    assert (await world.decide()).status == JobStatus.COMPLETE


# --- Writing the outcome --------------------------------------------------------------------


async def test_each_round_has_one_outcome(world: World, reviewer: ScriptedReviewer) -> None:
    await _finished(world, reviewer)
    await world.gate.decide(world.job_id)
    job = await world.row()
    await world.change(type(job), job.id, round=2)
    await world.gate.decide(world.job_id)
    async with world.services.database.session() as session:
        rounds = await session.scalars(
            select(OutcomeRow.round).where(OutcomeRow.job_id == world.job_id)
        )
        assert sorted(rounds) == [1, 2]


async def test_a_worker_that_lost_the_job_cannot_decide(world: World) -> None:
    await world.job(clauses=["Compares prices"], epoch=4)
    with pytest.raises(Conflict):
        await world.gate.decide(world.job_id, epoch=3)
    assert (await world.row()).status == JobStatus.RUNNING


async def test_cancelling_says_what_happened_and_what_nobody_knows(world: World) -> None:
    await world.job(clauses=["Compares prices"])
    sent = await world.action("Offer")
    await world.action("Reminder", status=ActionStatus.UNKNOWN, receipt="")
    outcome = await world.gate.cancel(world.job_id, by="Owner")
    assert outcome.status == JobStatus.CANCELLED
    assert outcome.sent == [sent.id]
    assert any("may or may not have happened: “Reminder”" in d for d in outcome.disclosures)
    assert await world.gate.reconsider(world.job_id) is None


async def test_stopping_before_anything_was_made_leaves_nothing_to_settle(world: World) -> None:
    await world.job()
    outcome = await world.gate.cancel(world.job_id, by="Owner")
    assert outcome.headline == "Stopped before it was finished"
    assert outcome.gaps == [], "whoever stopped it waits for no check and no file"


async def test_the_preview_writes_nothing(world: World) -> None:
    await world.job(clauses=["Compares prices"])
    await world.gate.preview(world.job_id)
    assert (await world.row()).status == JobStatus.RUNNING


# --- Exactly what is affected becomes stale ---------------------------------------------------


@pytest.fixture
async def two_files(world: World, reviewer: ScriptedReviewer) -> dict[str, str]:
    await world.job(clauses=["Names one supplier", "Is polite"])
    ids = {
        "letter": await world.deliver(LETTER, filename="letter.txt"),
        "note": await world.deliver("Please call the first supplier on Monday.", filename="n.txt"),
    }
    async with world.services.database.session() as session:
        rows = await session.scalars(select(ClauseRow).where(ClauseRow.job_id == world.job_id))
        for row in rows:
            ids[row.text] = row.id
            row.deliverable_ids = [ids["letter" if row.number == 1 else "note"]]
    checks = await world.checks.run(world.job_id)
    assert {check.status for check in checks} == {CheckStatus.PASSED}
    return ids


async def test_a_new_version_touches_only_that_file(
    world: World, two_files: dict[str, str]
) -> None:
    await world.deliver(LETTER + "\nKind regards from all of us.\n", filename="letter.txt")
    stale = [check for _, check in await world.stale()]
    assert {check.deliverable_id for check in stale} == {two_files["letter"], None}
    clauses = {check.clause_id for check in stale if check.clause_id}
    assert clauses == {two_files["Names one supplier"]}


async def test_a_reworded_requirement_touches_its_own_check(
    world: World, two_files: dict[str, str]
) -> None:
    await world.change(ClauseRow, two_files["Is polite"], text="Is friendly")
    stale = await world.stale()
    # `request_answered` holds the result to the brief as a whole.
    assert {check.clause_id for key, check in stale if key == "requirement_met"} == {
        two_files["Is polite"]
    }
    assert {key for key, _ in stale} == {"requirement_met", "request_answered"}


async def test_a_changed_fact_touches_what_compares_facts(
    world: World, two_files: dict[str, str]
) -> None:
    await world.fact("price", "first supplier", [two_files["letter"]])
    assert await world.stale() == []  # a new check, and nothing else changes
    assert (await world.run())["facts_agree"].status == CheckStatus.PASSED
    await world.change(DeliverableRow, two_files["note"], stale_reason="The price changed.")
    assert {key for key, _ in await world.stale()} == {"facts_agree"}
    result = (await world.run())["facts_agree"]
    assert result.status == CheckStatus.FAILED
    assert "was not updated" in result.summary


async def test_only_what_is_due_is_made_again(
    world: World, reviewer: ScriptedReviewer, two_files: dict[str, str]
) -> None:
    before = len(reviewer.requests)
    await world.checks.run(world.job_id)
    assert len(reviewer.requests) == before
    await world.change(ClauseRow, two_files["Is polite"], text="Is friendly")
    await world.checks.run(world.job_id)
    assert len(reviewer.requests) == before + 2


async def test_a_withdrawn_requirement_loses_its_check(
    world: World, two_files: dict[str, str]
) -> None:
    await world.change(ClauseRow, two_files["Is polite"], active=False)
    checks = await world.checks.plan(world.job_id)
    assert two_files["Is polite"] not in {check.clause_id for check in checks}


# --- Disclosures --------------------------------------------------------------------------------


async def test_a_review_by_the_same_model_is_labelled(world: World) -> None:
    await world.job(clauses=["Names one supplier"], review_model=None)
    await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE
    said = " ".join(outcome.usual)
    assert not any("has judged it" in each for each in outcome.disclosures)
    assert "Only the model that did the work has judged it" in said
    assert (await world.now())["requirement_met"].same_model_review


async def test_a_confirmed_action_alone_is_worth_something(world: World) -> None:
    await world.job(clauses=["The offer is sent"])
    row = await world.action()
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    await world.change(ActionRow, row.id, status=ActionStatus.DENIED)
    assert (await world.gate.preview(world.job_id)).status == JobStatus.BLOCKED


async def test_a_refused_action_is_told_although_every_check_passed(world: World) -> None:
    await world.job(clauses=["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    row = await world.action(status=ActionStatus.DENIED, decided_by="Ann")
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE
    await world.action(status=ActionStatus.DENIED, decided_by="Ann")  # proposed again, in vain
    outcome = await world.gate.preview(world.job_id)
    [told] = [each for each in outcome.disclosures if "refused" in each]
    assert told == f"Ann refused: “{row.title}” to {row.destination}. Nothing was sent."
    await world.change(ActionRow, row.id, decided_by="your limits")
    preview = await world.gate.preview(world.job_id)
    assert any(each.startswith("The limits of this job refused: ") for each in preview.disclosures)


async def test_what_no_assistant_reported_on_is_told_to_the_person_and_the_reviewer(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Compares the parts"])
    await world.deliver("The parts of the fleet are compared here.\n")
    # What it was asked for, how it ended the first time, and how the second time.
    for title, *ends in (
        ("the fleet", (StrandStatus.DONE, "engine", "There are 52 buses.")),
        ("the costs", (StrandStatus.STOPPED, "Ann", "")),
        ("the depots", (StrandStatus.FAILED, "engine", "")),
        ("the tyres", (StrandStatus.DONE, "engine", "")),  # it had used all of its steps
        (
            "the drivers",
            (StrandStatus.DONE, "engine", "There are 90 drivers."),
            (StrandStatus.STOPPED, "Ann", ""),
        ),
    ):
        strand = StrandRow(
            job_id=world.job_id,
            role=StrandRole.ASSISTANT,
            title=title,
            model="m",
            created_at=MOMENT,
        )
        await world.add(strand)
        async with world.services.database.session() as session:
            row = await session.get_one(StrandRow, strand.id)
            for status, actor, report in ends:
                await end_assistant(
                    session,
                    world.services.events,
                    row,
                    status,
                    at=MOMENT,
                    report=report,
                    actor=actor,
                )
    outcome = await world.decide()
    told = [each for each in outcome.disclosures if "before there was a report" in each]
    assert told == [
        "Ann stopped the work on “the costs” before there was a report, so that may be missing.",
        "The work on “the depots” and “the tyres” ended before there was a report, so that may be "
        "missing.",
    ]
    [asked] = [each for each in reviewer.shown if "Requirement: Compares the parts" in each]
    assert all(each in asked for each in told)
