"""A choice from the text that recommends to what a person changes about it afterwards."""

import asyncio
import io
from datetime import UTC, datetime

import openpyxl
import pytest

from dobby.choices.drafting import Cell, Draft
from dobby.choices.setting_out import Choices
from dobby.choices.workbook import choice_workbook
from dobby.contract import (
    Choice,
    CommandKind,
    Importance,
    ImportanceChange,
    JobStatus,
)
from dobby.core.errors import Conflict, Invalid
from dobby.engine import wording
from dobby.store.tables import ChoiceRow
from tests.support.choosing import PRICE, WAIT, matter, value

from .test_rounds import revise, say
from .world import World

REQUEST = "Which supplier should we take? Price matters a lot, and time a bit."
TEXT = (
    "# Supplier\n\nWe recommend Brandt.[^c{claim}] It delivers six weeks earlier, and Kranz is "
    "only a little cheaper.\n"
)
OPTIONS = {"Brandt": (48_000, 8), "Kranz": (44_000, 14)}


async def weigh(world: World, **changes) -> tuple[Choice, int]:
    services = world.services
    choices = Choices(services.database, services.events, services.clock, services.evidences)
    draft = Draft(
        question="Which supplier should we take?",
        options=list(OPTIONS),
        criteria=[
            PRICE.model_copy(update={"said": "Price matters a lot"}),
            WAIT.model_copy(update={"said": "time a bit"}),
        ],
        values=[
            Cell(name, each.name, value(given).model_copy(update={"claim": None, "reason": "seen"}))
            for name, row in OPTIONS.items()
            for each, given in zip((PRICE, WAIT), row, strict=True)
        ],
        **changes,
    )
    return await choices.set_out(world.job_id, draft)


async def finished(world: World) -> Choice:
    await world.job(REQUEST, ["Recommends one supplier"], to_choose=True)
    choice, claim = await weigh(world)
    await world.deliver(TEXT.format(claim=claim), filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    return choice


async def change(world: World, choice: Choice, importance: str, criterion: str = "delivery time"):
    wanted = ImportanceChange(criterion=criterion, importance=Importance(importance))
    return await world.services.choices.set_importance(world.job_id, choice.id, wanted, world.owner)


async def test_the_text_that_no_longer_agrees_is_found_without_a_model(world, reviewer) -> None:
    choice = await finished(world)
    asked = len(reviewer.requests)
    changed = await change(world, choice, "none")
    says = "The text recommends Brandt, and Kranz comes first here."
    assert (changed.winner, changed.text_says) == ("Kranz", says)
    detail = await world.services.jobs.detail(world.job_id)
    assert detail.status == JobStatus.PARTIAL
    assert [each.text_says for each in detail.choices] == [says]
    assert detail.outcome is not None
    [gap] = detail.outcome.gaps
    assert says in gap.text

    back = await change(world, choice, "some")
    assert (back.winner, back.text_says) == ("Brandt", "")
    assert (await world.row()).status == JobStatus.COMPLETE
    assert len(reviewer.requests) == asked, "a changed importance costs no call of a model"


async def test_a_change_that_leaves_the_same_first_makes_nothing_stale(world, reviewer) -> None:
    choice = await finished(world)
    await change(world, choice, "most")
    assert await world.stale() == []
    assert (await world.row()).status == JobStatus.COMPLETE


async def test_a_recommendation_that_nobody_marked_is_a_gap(world, reviewer) -> None:
    await world.job(REQUEST, ["Recommends one supplier"], to_choose=True)
    await weigh(world)
    await world.deliver("# Supplier\n\nWe recommend Kranz.\n", filename="letter.txt")
    check = (await world.run())["recommendation_matches"]
    assert check.status == "failed"


async def test_another_recommendation_with_its_reason_passes(world, reviewer) -> None:
    await world.job(REQUEST, ["Recommends one supplier"], to_choose=True)
    choice, claim = await weigh(world, instead="Kranz", because="They know the building.")
    assert choice.instead == "Dobby recommends Kranz all the same: They know the building."
    text = f"Take Kranz.[^c{claim}] Brandt comes first by the figures, but Kranz knows the house."
    await world.deliver(text, filename="letter.txt")
    assert (await world.run())["recommendation_matches"].status == "passed"


async def test_a_job_without_a_choice_has_no_such_check(world, reviewer) -> None:
    await world.job()
    await world.deliver("Nothing to choose.", filename="letter.txt")
    assert "recommendation_matches" not in await world.run()


async def test_what_they_set_stays_in_later_rounds_and_goes_back_with_them(
    world, reviewer, clock
) -> None:
    choice = await finished(world)
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Shorter, please.")
    await change(world, choice, "none")
    [now] = (await world.services.jobs.detail(world.job_id)).choices
    assert now.criteria[1].set_by == world.owner.name
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    [then] = (await world.services.jobs.detail(world.job_id)).choices
    assert (then.winner, then.criteria[1].set_by) == ("Brandt", "")


async def test_a_round_keeps_the_choice_and_the_mark_it_ended_with(world, reviewer, clock) -> None:
    choice = await finished(world)
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Shorter, please.")
    await weigh(world, instead="Kranz", because="They know the building.")
    first = await world.services.round_history.detail(world.job_id, 1)
    assert [(each.id, each.winner, each.instead) for each in first.choices] == [
        (choice.id, "Brandt", "")
    ]
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    [then] = (await world.services.jobs.detail(world.job_id)).choices
    assert (then.instead, then.text_says) == ("", "")


async def test_a_round_that_ended_with_another_recommendation_says_so(
    world, reviewer, clock
) -> None:
    choice = await finished(world)
    await change(world, choice, "none")
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Bring the text in line.")
    [then] = (await world.services.round_history.detail(world.job_id, 1)).choices
    assert then.text_says == "The text recommends Brandt, and Kranz comes first here."


async def test_the_agent_sees_what_they_set(world, reviewer) -> None:
    choice = await finished(world)
    await change(world, choice, "none")
    async with world.services.database.session() as session:
        row = await session.get_one(ChoiceRow, choice.id)
    said = wording.choice(row)
    assert "Kranz comes first" in said
    assert f"delivery time does not count (set by {world.owner.name}; keep it)" in said


async def test_changes_at_the_same_moment_all_count(world, reviewer) -> None:
    choice = await finished(world)
    levels = ("none", "most", "none")
    await asyncio.gather(
        *(change(world, choice, each) for each in levels), change(world, choice, "most", "price")
    )
    [now] = (await world.services.jobs.detail(world.job_id)).choices
    assert [each.set_by for each in now.criteria] == [world.owner.name] * 2
    agree = JobStatus.PARTIAL if now.text_says else JobStatus.COMPLETE
    assert (await world.row()).status == agree


async def test_what_cannot_be_set(world, reviewer) -> None:
    choice = await finished(world)
    await change(world, choice, "none")
    with pytest.raises(Invalid, match="Something has to count"):
        await change(world, choice, "none", "price")
    with pytest.raises(Conflict, match="changed meanwhile"):
        await change(world, choice, "some", "colour")


async def test_the_workbook_has_the_same_result_beside_live_formulas(world, reviewer) -> None:
    choice = await finished(world)
    name, data = await world.services.choice_reader.workbook(world.job_id, choice.id)
    assert name == "Which supplier should we take.xlsx"
    shown = openpyxl.load_workbook(io.BytesIO(data), data_only=True)["Choice"]
    live = openpyxl.load_workbook(io.BytesIO(data))["Choice"]
    assert shown["A2"].value == "Brandt comes first"
    assert str(live["A2"].value).startswith("=IFERROR(")
    assert [cell.value for cell in shown[9]] == ["Brandt", 48_000, 8, "yes", "comes first"]
    assert live["B5"].value == "a lot"


async def test_a_name_that_looks_like_a_formula_stays_a_name() -> None:
    odd = matter([PRICE], {"=1+1": (10,), "B": (20,)})
    hostile = {1: "=HYPERLINK(1)\x0b\x1f"}  # what a file of somebody else may hold
    data = choice_workbook(odd, hostile, datetime(2026, 12, 30, tzinfo=UTC))
    sheet = openpyxl.load_workbook(io.BytesIO(data))["Choice"]
    assert (sheet["A9"].value, sheet["A9"].data_type) == ("=1+1", "s")


@pytest.mark.parametrize(
    ("said", "text", "status"),
    [
        ("Forget the comparison, just list what a lift needs.", "It needs a shaft.", "passed"),
        ("No comparison. Write the order to Kranz.", "Dear Kranz, we order the lift.", "passed"),
        # Their words did not ask for these, so nobody may leave the mark out.
        ("Shorter, please.", "Take Kranz.", "failed"),
        ("Why not Kranz?", "Take Kranz.", "failed"),
        ("Shorter, please.", "Brandt is quicker, and Kranz is cheaper. Take Kranz.", "failed"),
    ],
)
async def test_a_comparison_that_they_drop_needs_no_recommendation(
    world, reviewer, clock, said: str, text: str, status: str
) -> None:
    await finished(world)
    clock.advance(60)
    await revise(world, clock, said)
    await world.deliver(f"# Lift\n\n{text}\n", filename="letter.txt")
    assert (await world.run())["recommendation_matches"].status == status
