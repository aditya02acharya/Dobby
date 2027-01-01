"""The sentence over a result: the agent's own, once it was held against the work."""

import pytest

from dobby.contract import ActionStatus, JobStatus
from dobby.evidence.stated import Material

from .reviewer import ScriptedReviewer
from .world import World

LETTER = "# Offer\n\nWe recommend the first supplier: it costs $4,200 from 1 March 2027.\n"
SAID = "The first supplier is cheapest, at $4,200"


async def _handed_in(world: World, headline: str) -> None:
    await world.job("Recommend a supplier.", ["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    await world.tool_call(
        "submit", {}, {"report": "", "headline": headline}, finished_at=world.services.clock.now()
    )


async def test_the_headline_says_the_result(world, reviewer) -> None:
    await _handed_in(world, SAID)
    outcome = await world.decide()
    assert (outcome.status, outcome.headline) == (JobStatus.COMPLETE, SAID)
    assert (await world.row()).headline == SAID


async def test_a_figure_that_is_not_in_the_work_costs_it_its_place(world, reviewer) -> None:
    await _handed_in(world, "The first supplier is cheapest, at $3,900")
    assert (await world.decide()).headline == "Complete"


async def test_so_does_a_reviewer_who_reads_the_work_otherwise(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await _handed_in(world, SAID)
    reviewer.problems = lambda _: [
        {"where": "the first supplier", "problem": "Not so.", "fix": "Say so.", "must_fix": True}
    ]
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    assert outcome.headline == "Not so.", "and not what the agent says"


@pytest.mark.parametrize(
    ("headline", "stated"),
    [
        ("It costs $4,200", True),
        ("It costs 4,200", True),
        ("It costs €4,200", False),
        ("It starts on 1 March 2027", True),
        ("It starts on 2 March 2027", False),
        ("The first one is best", True),
    ],
)
def test_figures_and_dates_are_looked_up_with_their_units(headline: str, stated: bool) -> None:
    assert Material(LETTER).states(headline) == stated


@pytest.mark.parametrize("place", ["report", "headline"])
async def test_where_nothing_came_of_it_the_agent_says_why(world: World, place: str) -> None:
    await world.job("Repair it.", ["It starts again"])
    said = "Without the trace the fault was not found."
    handed = {"report": "", "headline": "", place: said}
    await world.tool_call("submit", {}, handed, finished_at=world.services.clock.now())
    outcome = await world.decide()
    assert outcome.status == JobStatus.BLOCKED
    assert outcome.said == said
    assert not any(said in each for each in outcome.disclosures)


async def test_of_an_unfinished_result_it_says_what_is_missing(
    world: World, reviewer: ScriptedReviewer
) -> None:
    """Also when nothing is wrong and the agent has said something of it."""
    await _handed_in(world, SAID)
    await world.decide()
    await world.action(
        status=ActionStatus.PROPOSED, decided_by=None, destination="a@b.example " * 50
    )
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    begins = "This waits for approval and has not happened: “Send the offer” to a@b.example"
    assert outcome.headline.startswith(begins)
    assert outcome.headline.endswith("…")
    assert len(outcome.headline) <= 240


async def test_where_nothing_was_made_it_says_so(world: World) -> None:
    await world.job("Recommend a supplier.", ["Names one supplier"])
    outcome = await world.gate.decide(world.job_id)
    assert (outcome.status, outcome.headline) == (JobStatus.BLOCKED, "There is no result.")
