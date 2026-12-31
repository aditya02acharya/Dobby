"""Rounds from one outcome to the next: what is kept, what counts anew, and going back."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from dobby.contract import (
    CheckStatus,
    ClauseEdit,
    ClauseOrigin,
    Command,
    CommandCreate,
    CommandEdit,
    CommandKind,
    CommandStatus,
    CommandTiming,
    Digest,
    JobMode,
    JobStatus,
    Limits,
    MaterialUse,
    Minor,
    Outcome,
    Phase,
    RoundStatus,
    Standing,
)
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.jobs.rounds import RoundTerms
from dobby.store.tables import (
    CheckRow,
    ClauseRow,
    CommandRow,
    JobFileRow,
    JobRow,
    LockedPassageRow,
    OutcomeRow,
    QuestionRow,
    RoundRow,
    StrandStatus,
)
from tests.support.clock import FakeClock
from tests.support.points import point
from tests.support.rows import MOMENT

from .reviewer import WORKER, approve, reject
from .test_material import give
from .world import World

LETTER = "# Offer\n\nWe recommend the first supplier.\n\nIts price is lower than the other one.\n"
FRENCH = "# Offre\n\nNous recommandons le premier fournisseur.\n\nSon prix est plus bas.\n"


async def finished(world: World, clock: FakeClock, **changes: Any) -> str:
    """Round 1: a letter that passes everything. Returns the deliverable."""
    await world.job("Recommend a supplier.", ["Names one supplier"], **changes)
    letter = await world.deliver(LETTER, filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    clock.advance(60)
    return letter


async def say(world: World, kind: CommandKind, text: str = "", **more: Any) -> Command:
    wanted = CommandCreate(kind=kind, text=text, **more)
    return await world.services.commands.send(world.job_id, wanted, world.owner)


async def revise(world: World, clock: FakeClock, text: str, **more: Any) -> Command:
    """Round 2 as the worker sees it once it has applied the instruction and answered."""
    command = await say(world, CommandKind.REVISE, text, **more)
    await followed(world, command)
    clock.advance(60)
    return command


async def followed(world: World, command: Command) -> None:
    values = {"status": CommandStatus.APPLIED, "applied_at": world.services.clock.now()}
    await world.change(CommandRow, command.id, seen_at_step=1, **values)
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)


async def stop(world: World, **more: Any) -> None:
    await say(world, CommandKind.CANCEL, **more)
    await world.gate.cancel(world.job_id, by=world.owner.name)
    async with world.services.database.session() as session:
        for row in await session.scalars(
            select(CommandRow).where(
                CommandRow.job_id == world.job_id, CommandRow.kind == CommandKind.CANCEL
            )
        ):
            row.status = CommandStatus.APPLIED


async def detail(world: World) -> Any:
    return await world.services.jobs.detail(world.job_id)


# --- What no assistant reported on ----------------------------------------------------------

_GAVE_UP = (StrandStatus.FAILED, "engine", "")
_REPORTED = (StrandStatus.DONE, "engine", "There are four.")


def missing(outcome: Outcome) -> list[str]:
    return [each for each in outcome.disclosures if "before there was a report" in each]


async def test_what_no_assistant_reported_on_is_said_until_somebody_covers_it(
    world, reviewer, clock
) -> None:
    await world.job("Recommend a supplier.", ["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    await world.assistant("the depots", _GAVE_UP)
    said = missing(await world.decide())
    assert said == [
        "The work on “the depots” ended before there was a report, so that may be missing."
    ]
    clock.advance(60)
    await revise(world, clock, "Shorter.")
    await world.assistant("the prices", _REPORTED)
    assert missing(await world.decide()) == said, "the letter still rests on it"
    clock.advance(60)
    await revise(world, clock, "And the depots?")
    await world.assistant("The depots", _REPORTED)
    assert missing(await world.decide()) == []


@pytest.mark.parametrize(
    ("titles", "last_reports", "told"),
    [
        (["the depots", "The depots (2)"], True, []),
        (["route (7)", "route (8)"], True, ["route (7)"]),  # numbers of the lead's own
        (["costs (2024)", "costs (2025)"], True, ["costs (2024)"]),
        # The first dealt with what was known by then, and the second was asked for more.
        (["the prices", "the prices (2)"], False, ["the prices (2)"]),
        (["the prices", "The prices"], False, ["The prices"]),
    ],
)
async def test_only_a_later_report_on_the_same_part_covers_it(
    world, reviewer, clock, titles: list[str], last_reports: bool, told: list[str]
) -> None:
    await world.job("Recommend a supplier.", ["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    first, second = (_GAVE_UP, _REPORTED) if last_reports else (_REPORTED, _GAVE_UP)
    await world.assistant(titles[0], first)
    clock.advance(60)
    await world.assistant(titles[1], second)
    said = missing(await world.decide())
    assert said == [
        f"The work on “{each}” ended before there was a report, so that may be missing."
        for each in told
    ]


async def test_a_round_that_was_left_behind_misses_nothing(world, reviewer, clock) -> None:
    await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.assistant("the depots", _GAVE_UP)
    assert missing(await world.decide())
    clock.advance(60)
    followed_up = await say(world, CommandKind.REVISE, from_round=1)
    await followed(world, followed_up)
    assert missing(await world.decide()) == []


async def test_a_round_that_was_set_aside_misses_nothing(world, reviewer, clock) -> None:
    await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.assistant("the depots", _GAVE_UP)
    await stop(world, keep="earlier")
    assert missing((await detail(world)).outcome) == []
    clock.advance(60)
    await revise(world, clock, "In German.")
    assert missing(await world.decide()) == []


async def test_the_lead_can_cover_it_by_itself(world, reviewer, clock) -> None:
    """The reviewer, who was told of the missing report, found the line open and then met."""
    await world.job("List the depots.", ["Lists every depot"])
    letter = await world.deliver(LETTER, filename="letter.txt")
    await world.assistant("the depots", _GAVE_UP, lines=[1])
    reviewer.clause = lambda *_: reject("There is no list.")
    assert missing(await world.decide())
    clock.advance(60)
    await revise(world, clock, "The depots are missing.")
    assert missing(await world.decide()), "it is still open"
    reviewer.clause = approve
    text = f"{LETTER}\nThe depots are in Leeds and in York.\n"
    await world.services.deliverables.write(world.job_id, letter, text.encode())
    assert missing(await world.decide()) == []


# --- Opening -------------------------------------------------------------------------------


async def test_a_round_has_its_own_money_time_and_model(world, reviewer, clock) -> None:
    last_week = (clock.now() + timedelta(hours=1)).isoformat()
    stated = {"budget_usd": "5", "deadline_at": last_week, "blocked_domains": ["example.org"]}
    await finished(world, clock, limits=stated, working_seconds=1200.0)
    await world.change(JobRow, world.job_id, brief_limits=[{"field": "deadline_at",
        "value": last_week, "clause_id": None}])  # fmt: skip
    clock.advance(7 * 24 * 3600)
    other = f"{world.gateway_id}/{WORKER}"
    await world.change(JobRow, world.job_id, model="gone/model")
    await say(
        world,
        CommandKind.REVISE,
        "Also name the second best.",
        model=other,
        limits=Limits(budget_usd=Decimal(3), working_minutes=30),
    )
    now = await detail(world)
    assert (now.round, now.status, now.phase) == (2, JobStatus.QUEUED, Phase.WORK)
    assert now.model == other
    assert (now.limits.budget_usd, now.limits.deadline_at) == (Decimal(3), None)
    assert now.limits.blocked_domains == ["example.org"]
    assert (now.spend.limit_usd, now.spend.round_usd) == (Decimal(3), 0)
    assert (now.time.working_seconds, now.time.round_working_seconds) == (1200, 0)
    [first, second] = now.rounds
    assert (first.status, first.outcome.status) == (RoundStatus.DONE, JobStatus.COMPLETE)
    assert first.working_seconds == 1200
    assert first.spent_usd == now.spend.spent_usd > 0
    assert (second.status, second.text, second.model) == (
        RoundStatus.OPEN,
        "Also name the second best.",
        other,
    )
    kinds = [event.type for event in await world.services.events.read(job_id=world.job_id)]
    assert kinds.index("round.closed") < kinds.index("round.opened")


async def test_a_worker_that_is_letting_go_of_an_ended_job_loses_it(world, reviewer, clock) -> None:
    """Otherwise it would apply the revision itself, without the terms that came with it."""
    await finished(world, clock)
    until = clock.now() + timedelta(seconds=30)
    await world.change(JobRow, world.job_id, lease_owner="w1", lease_until=until, epoch=7)
    await say(world, CommandKind.REVISE, "Shorter.", limits=Limits(budget_usd=Decimal(2)))
    row = await world.row()
    assert (row.round, row.epoch, row.lease_owner) == (2, 8, None)
    assert row.limits["budget_usd"] == "2"


async def test_terms_that_cannot_be_are_refused_before_a_round_opens(world, reviewer, clock):
    await finished(world, clock)
    for wish, why in (
        ({"model": "gone/model"}, "not offered"),
        ({"limits": Limits(deadline_at=clock.now())}, "already passed"),
        ({"limits": Limits(allowed_models=["other/model"])}, "do not permit"),
        ({"from_round": 1}, "is what there is now"),
        ({"from_round": 9}, "no round 9"),
    ):
        with pytest.raises(Invalid, match=why):
            await say(world, CommandKind.REVISE, "Shorter.", **wish)
    assert (await world.row()).round == 1


async def test_what_changed_in_a_file_is_told_by_its_paragraphs(world, reviewer, clock) -> None:
    letter = await finished(world, clock)
    await revise(world, clock, "Say what it costs.")
    await world.deliver(LETTER + "\nIt costs $400.\n", filename="letter.txt")
    [_, second] = (await detail(world)).rounds
    [file] = second.files
    assert (file.deliverable_id, file.before, file.after) == (letter, 1, 2)
    assert (file.changed, file.of, file.first) == (1, 4, ["It costs $400."])


async def test_a_round_that_changed_nothing_says_so(world, reviewer, clock) -> None:
    """Every check still passes, so the stamp alone would read as if the change had been made."""
    await finished(world, clock)
    await revise(world, clock, "Say what it costs.")
    unchanged = "Nothing in the result was changed in this round."
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE
    assert unchanged in outcome.disclosures

    await world.deliver(LETTER + "\nIt costs $400.\n", filename="letter.txt")
    assert unchanged not in (await world.decide()).disclosures


async def test_a_round_is_opened_as_it_was(world, reviewer, clock) -> None:
    letter = await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.source("Offer A", title="First", retrieved_at=clock.now())
    async with world.services.database.session() as session:
        clause = await session.scalar(select(ClauseRow).where(ClauseRow.job_id == world.job_id))
    edit = ClauseEdit(text="Nomme un fournisseur")
    await world.services.briefs.edit(world.job_id, clause.id, edit, world.owner)
    await world.deliver(FRENCH, filename="letter.txt")
    history = world.services.round_history
    first = await history.detail(world.job_id, 1)
    assert [each.text for each in first.brief.clauses] == ["Names one supplier"]
    assert first.versions == {letter: 1}
    assert first.sources == []
    assert {each.status for each in first.checks} == {CheckStatus.PASSED}
    assert first.limits.budget_usd == Decimal(5)
    with pytest.raises(Conflict, match="still under way"):
        await history.detail(world.job_id, 2)
    with pytest.raises(NotFound):
        await history.detail(world.job_id, 3)


# --- Accepted gaps -------------------------------------------------------------------------


async def test_an_accepted_gap_that_fails_again_is_asked_again(world, reviewer, clock) -> None:
    reviewer.clause = lambda clause, _: reject("It names two.") if "one" in clause else {}
    await world.job("Recommend a supplier.", ["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    reviewer.clause = lambda clause, content: (
        reject("It names two.") if clause == "Names one supplier" else _met(content)
    )
    await world.decide()
    failed = (await world.now())["requirement_met"]
    await world.checks.waive(world.job_id, failed.id, "Two are fine", world.owner)
    assert (await world.row()).status == JobStatus.COMPLETE
    clock.advance(60)

    await revise(world, clock, "Shorter.")
    await world.deliver("# Offer\n\nWe name nobody at all in this one.\n", filename="letter.txt")
    reviewer.clause = lambda clause, content: (
        reject("It names nobody.") if clause == "Names one supplier" else _met(content)
    )
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    [gap] = [each for each in outcome.gaps if each.clause_id]
    assert "accepted in round 1" in gap.finding
    assert "It names two." in gap.finding
    assert "It now says: It names nobody." in gap.finding
    assert gap.text == "“Names one supplier” is not met: it names nobody."
    assert gap.to_do == (
        "You accepted it in round 1, as it was then. Accept it again, or tell Dobby to correct it."
    )
    assert gap.resolution == "you accept it again"
    check = (await world.now())["requirement_met"]
    assert check.accepted_in == 1

    # Whatever a person says about the line ends the acceptance, so the agent repairs it again.
    clock.advance(60)
    [clause] = (await detail(world)).brief.clauses
    await say(world, CommandKind.REVISE, "One, please.", clause_id=clause.id)
    async with world.services.database.session() as session:
        row = await session.get_one(CheckRow, check.id)
        assert (row.accepted_in, row.accepted_finding) == (None, "")


def _met(content: str) -> dict[str, Any]:
    line = next(each for each in content.splitlines() if len(each.split()) > 3)
    return {"seen": "Yes.", "quote": line, "verdict": "met", "missing": ""}


# --- Stopping, and keeping the result before ---------------------------------------------------


async def test_the_result_that_stands_again_asks_what_it_asked(world, clock) -> None:
    await finished(world, clock)
    made = Digest(came_of_it="The first is cheaper.", minor=[Minor(text="One page has no date.")])
    async with world.services.database.session() as session:
        first = (await session.scalars(select(OutcomeRow))).one()
        assert Digest.model_validate(first.digest) == Digest(), "nothing makes one yet"
        first.digest = made.model_dump(mode="json")
    await revise(world, clock, "Shorter.")
    await stop(world, keep="earlier")
    after = await detail(world)
    assert after.outcome.digest == after.rounds[0].outcome.digest == made


async def test_the_result_before_a_stopped_round_stands_again(world, reviewer, clock) -> None:
    letter = await finished(world, clock)
    owner, services = world.owner, world.services
    await services.deliverables.settle(
        world.job_id, letter, "We recommend the first supplier.", owner
    )
    await world.checks.run(world.job_id)
    await world.gate.reconsider(world.job_id)
    clock.advance(60)
    before = await detail(world)
    asked = len(reviewer.requests)

    word = await revise(world, clock, "In French, and send it.")
    await world.add(point(world.job_id, clock.now(), text="Which dialect?"))
    extra = await world.deliver("# Prices\n\nThey are listed here.\n", filename="prices.md")
    async with services.database.session() as session:
        lock = await session.scalar(select(LockedPassageRow))
        await session.delete(lock)
        session.add(
            ClauseRow(
                job_id=world.job_id, number=2, text="In French", origin=ClauseOrigin.READ,
                words="In French", command_id=word.id, round=2,
            )
        )  # fmt: skip
    await world.deliver(FRENCH, filename="letter.txt")
    sent = await world.action("Offer", finished_at=clock.now())
    clock.advance(60)
    await stop(world, keep="earlier")

    after = await detail(world)
    assert len(reviewer.requests) == asked, "no review may be paid"
    assert (after.status, after.headline) == (JobStatus.COMPLETE, before.headline)
    [file] = after.deliverables
    assert (file.id, file.current_version, len(file.versions)) == (letter, 3, 3)
    assert file.versions[0].sha256 == file.versions[2].sha256
    assert [each.text for each in file.locked] == ["We recommend the first supplier."]
    assert [each.text for each in after.brief.clauses if each.active] == ["Names one supplier"]
    assert after.questions == []
    assert after.commands[0].standing == Standing.WITHDRAWN
    assert after.outcome.sent == [sent.id]
    assert "This was done after round 1 and stays done: “Offer”" in after.outcome.disclosures[0]
    assert {
        each.name: each.status for each in after.checks if each.status != CheckStatus.PASSED
    } == {}
    assert [each.status for each in after.rounds] == [RoundStatus.DONE, RoundStatus.SET_ASIDE]
    # What only the stopped round had is stored, and belongs to nothing.
    assert await services.deliverables.text(world.job_id, extra)

    # A person's later change to an ended job judges it again, and it is still the same work.
    [clause] = [each for each in after.brief.clauses if each.active]
    await services.briefs.edit(world.job_id, clause.id, ClauseEdit(unchanged_by="x"), owner)
    renewed = await world.gate.reconsider(world.job_id)
    assert renewed.status == JobStatus.COMPLETE, renewed.gaps

    # And work goes on from it.
    clock.advance(60)
    await revise(world, clock, "Shorter.")
    await world.deliver("# Offer\n\nWe recommend the first supplier.\n", filename="letter.txt")
    [again] = (await detail(world)).deliverables
    assert again.current_version == 4


async def test_stopping_can_also_keep_what_there_is_now(world, reviewer, clock) -> None:
    await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.deliver(FRENCH, filename="letter.txt")
    await stop(world)
    after = await detail(world)
    assert after.status == JobStatus.CANCELLED
    assert after.deliverables[0].current_version == 2
    assert [each.status for each in after.rounds] == [RoundStatus.DONE, RoundStatus.DONE]


# --- Going back ----------------------------------------------------------------------------------


async def test_going_back_opens_a_round_that_starts_from_an_earlier_one(world, reviewer, clock):
    letter = await finished(world, clock)
    guess = point(world.job_id, clock.now(), assumption="By post", number=1)
    await world.add(guess)
    await world.gate.reconsider(world.job_id)
    clock.advance(60)
    await revise(world, clock, "In French.")
    await world.services.briefs.answer(world.job_id, guess.id, "By mail", world.owner)
    await world.change(QuestionRow, guess.id, seen_at_step=2)
    await world.deliver(FRENCH, filename="letter.txt")
    await world.decide()
    clock.advance(60)

    asked = len(reviewer.requests)
    await say(world, CommandKind.REVISE, from_round=1)
    now = await detail(world)
    assert (now.round, now.phase, now.status) == (3, Phase.CHECK, JobStatus.QUEUED)
    assert now.deliverables[0].versions[2].sha256 == now.deliverables[0].versions[0].sha256
    assert now.questions[0].answer is None
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE
    assert len(reviewer.requests) == asked, "results of unchanged work are not paid for twice"
    [_, _, third] = (await detail(world)).rounds
    assert (third.from_round, third.text, third.files) == (1, "", [])
    # Forward again is going back, too.
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=2)
    assert await world.services.deliverables.text(world.job_id, letter) == FRENCH


async def test_going_back_leaves_nothing_of_a_later_finding_on_a_check(world, reviewer, clock):
    """Also when the round ended with a version that did not keep all of it."""
    await finished(world, clock)
    await revise(world, clock, "In French.")
    later = {"spots": [{"words": "Son prix"}], "about": ["claim:2"], "own_fault": True}
    async with world.services.database.session() as session:
        first = await session.get_one(RoundRow, (world.job_id, 1))
        first.checks = [
            {name: value for name, value in check.items() if name not in later}
            for check in first.checks
        ]
        checks = (await session.scalars(select(CheckRow))).all()
    before = {check.id: check.summary for check in checks}
    for id_ in before:
        await world.change(CheckRow, id_, status=CheckStatus.FAILED, summary="No.", **later)
    await stop(world, keep="earlier")
    async with world.services.database.session() as session:
        checks = (await session.scalars(select(CheckRow))).all()
    assert {check.id: check.summary for check in checks} == before
    assert {check.status for check in checks} == {CheckStatus.PASSED}
    assert not any(check.spots or check.about or check.own_fault for check in checks)


async def test_a_file_that_came_later_is_left_out_and_comes_back(world, reviewer, clock) -> None:
    await finished(world, clock)
    await revise(world, clock, "Also a table of prices.")
    await world.deliver("# Prices\n\nThey are listed here.\n", filename="prices.md")
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Shorter.", from_round=1)
    assert [each.filename for each in (await detail(world)).deliverables] == ["letter.txt"]
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    clock.advance(60)
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=2)
    names = {each.filename for each in (await detail(world)).deliverables}
    assert names == {"letter.txt", "prices.md"}


async def test_a_file_that_was_only_promised_then_is_unwritten_again(world, reviewer, clock):
    await finished(world, clock)
    services = world.services
    plan = await services.deliverables.create(world.job_id, "document", "Plan", "plan.md")
    await world.gate.reconsider(world.job_id)
    clock.advance(60)
    await revise(world, clock, "Write the plan.")
    await world.deliver("# Plan\n\nFirst we choose a supplier.\n", filename="plan.md")
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Another plan.", from_round=1)
    now = next(each for each in (await detail(world)).deliverables if each.id == plan.id)
    assert now.current_version == 0
    await world.deliver("# Plan\n\nFirst we ask for offers.\n", filename="plan.md")
    now = next(each for each in (await detail(world)).deliverables if each.id == plan.id)
    assert now.current_version == 2


async def test_going_back_gives_a_shared_figure_its_value_of_then(world, reviewer, clock) -> None:
    letter = await finished(world, clock)
    facts = world.services.facts
    await facts.record(world.job_id, "price", "400")
    await world.gate.reconsider(world.job_id)
    clock.advance(60)
    await revise(world, clock, "Prices have changed.")
    await facts.record(world.job_id, "price", "450")
    await facts.record(world.job_id, "price", "500")
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    [fact] = await facts.of_job(world.job_id)
    assert (fact.value, letter) == ("400", letter)


async def test_going_back_gives_the_material_its_use_of_then(world, reviewer, clock) -> None:
    """What was taken away since is there again, what was put to another use has its use of then,
    and what came later is gone. A secret that was hidden since stays hidden."""
    await finished(world, clock)
    kept = {}
    for letter, more in {
        "A": {"use": MaterialUse.FOLLOW, "rules": [{"text": "Short"}], "rules_read_at": MOMENT},
        "B": {"show_secrets": True},
        "C": {"replaced_by": "B"},
    }.items():
        kept[letter] = await give(world, letter, f"{letter}.txt", letter, **more)
    await world.gate.reconsider(world.job_id)
    clock.advance(60)
    await revise(world, clock, "In French.")
    now = clock.now()
    for letter, more in {
        "A": {"use": MaterialUse.LOOK, "quotable": False, "rules": [], "rules_read_at": None},
        "B": {"show_secrets": False, "removed_at": now},
        "C": {"replaced_by": None},
    }.items():
        await world.change(JobFileRow, (world.job_id, kept[letter]), **more)
    await give(world, "D", "D.txt", "D", added_at=now)
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    async with world.services.database.session() as session:
        rows = {row.letter: row for row in await session.scalars(select(JobFileRow))}
    first = rows["A"]
    assert (first.use, first.quotable, first.rules) == (
        MaterialUse.FOLLOW,
        True,
        [{"text": "Short"}],
    )
    assert first.rules_read_at == MOMENT
    assert (rows["B"].removed_at, rows["B"].show_secrets) == (None, False)
    assert rows["C"].replaced_by == "B"
    assert rows["D"].removed_at is not None


async def test_going_back_judges_by_the_mode_and_rules_of_then(world, reviewer, clock) -> None:
    await finished(world, clock)
    clock.advance(60)
    await revise(world, clock, "In French.")
    await world.change(JobRow, world.job_id, mode=JobMode.DIRECT, rules_version=99)
    await world.decide()
    async with world.services.database.session() as session:
        first, second = await session.scalars(select(RoundRow).order_by(RoundRow.number))
    assert (second.mode, second.rules_version) == (JobMode.DIRECT, 99)
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    async with world.services.database.session() as session:
        job = await session.get_one(JobRow, world.job_id)
    assert (job.mode, job.rules_version) == (first.mode, first.rules_version)
    assert first.rules_version != 99


async def test_a_short_answer_is_one_again(world, reviewer, clock) -> None:
    await world.job("Which supplier?", mode=JobMode.DIRECT)
    await world.deliver("The first supplier is cheaper.", kind="answer", filename="answer.md")
    await world.decide()
    clock.advance(60)
    await revise(world, clock, "Make it a report.")
    await world.change(JobRow, world.job_id, mode=JobMode.SUBSTANTIAL)
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    assert (await world.row()).mode == JobMode.DIRECT


async def test_a_round_of_before_can_be_opened_and_not_gone_back_to(world, reviewer, clock):
    """Jobs from before rounds were kept: `jobs.round` counts them, and only some have a row."""
    await world.job("Recommend a supplier.", ["Names one supplier"], round=3)
    await world.deliver(LETTER, filename="letter.txt")
    now = clock.now()
    await world.add(
        RoundRow(
            job_id=world.job_id, number=1, by="Ann", opened_at=now, closed_at=now, model="m",
            status=RoundStatus.DONE,
        )
    )  # fmt: skip
    await world.decide()
    assert [each.number for each in (await detail(world)).rounds] == [1, 3]
    assert (await world.services.round_history.detail(world.job_id, 1)).versions == {}
    with pytest.raises(Conflict, match="was not kept"):
        await say(world, CommandKind.REVISE, from_round=2)


# --- Taking an instruction back ------------------------------------------------------------------


async def test_an_instruction_that_is_taken_back_takes_its_lines_along(world, reviewer, clock):
    await finished(world, clock)
    word = await revise(world, clock, "Also list the depots. In French.")
    first = (await detail(world)).brief.clauses[0]
    later = {"command_id": word.id, "words": "In French", "suggestion": ""}
    await world.change(ClauseRow, first.id, changed_by=[later])
    row: dict[str, Any] = {"job_id": world.job_id, "command_id": word.id, "round": 2}
    await world.add(
        ClauseRow(number=2, text="Lists the depots", origin=ClauseOrigin.READ, **row),
        ClauseRow(number=3, text="Lists chargers", origin=ClauseOrigin.CONFIRMED, **row),
    )
    services, owner = world.services, world.owner
    gone = await services.commands.change(world.job_id, word.id, CommandEdit(withdrawn=True), owner)
    assert (gone.standing, gone.status) == (Standing.WITHDRAWN, CommandStatus.WITHDRAWN)
    clauses = (await detail(world)).brief.clauses
    assert [each.active for each in clauses] == [True, False, True], "a confirmed line is theirs"
    assert clauses[0].changed_by == []
    held = await services.commands.change(
        world.job_id, word.id, CommandEdit(withdrawn=False, covered=True), owner
    )
    assert (held.standing, held.status) == (Standing.COVERED, CommandStatus.APPLIED)
    async with services.database.session() as session:
        row = await session.get_one(CommandRow, word.id)
        assert (row.seen_at_step, row.lines_read_at) == (None, None), "it is read as if new"


async def test_after_the_end_taking_back_only_prepares_the_next_round(world, reviewer, clock):
    await finished(world, clock)
    word = await revise(world, clock, "Also list the depots.")
    await world.add(
        ClauseRow(
            job_id=world.job_id, number=2, text="Lists the depots", origin=ClauseOrigin.READ,
            command_id=word.id, round=2,
        )
    )  # fmt: skip
    await world.decide()
    clock.advance(60)
    services = world.services
    await services.commands.change(world.job_id, word.id, CommandEdit(withdrawn=True), world.owner)
    after = await detail(world)
    assert after.status == JobStatus.COMPLETE
    assert {each.status for each in after.checks} == {CheckStatus.PASSED}, "nothing is overtaken"
    assert (await world.gate.reconsider(world.job_id)).status == JobStatus.COMPLETE
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Shorter.")
    assert [each.active for each in (await detail(world)).brief.clauses] == [True, False]


async def test_only_an_instruction_of_this_job_can_be_taken_back(world, reviewer, clock) -> None:
    await finished(world, clock)
    commands, edit = world.services.commands, CommandEdit(withdrawn=True)
    with pytest.raises(NotFound):
        await commands.change(world.job_id, "cmd_x", edit, world.owner)


async def test_an_instruction_that_met_the_end_opens_a_round_too(world, reviewer, clock) -> None:
    """The engine opens it, with nothing but the instruction."""
    await finished(world, clock)
    row = CommandRow(
        job_id=world.job_id, number=1, kind=CommandKind.STEER, timing=CommandTiming.AFTER_STEP,
        text="Shorter.", by="Ann", at=clock.now(),
    )  # fmt: skip
    async with world.services.database.session() as session:
        session.add(row)
        job = await session.get_one(JobRow, world.job_id, with_for_update=True)
        opened = await world.services.rounds.open(session, job, row, RoundTerms())
        assert (opened.number, opened.by, row.round) == (2, "Ann", 2)
