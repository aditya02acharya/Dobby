"""The sentence over a result: the agent's own, once it was held against the work."""

from types import SimpleNamespace
from typing import cast

import pytest

from dobby.checks.gate import _is_stated
from dobby.checks.plan import PlannedCheck
from dobby.checks.words import headline
from dobby.contract import CheckStatus, Gap, JobStatus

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
    assert outcome.headline == outcome.gaps[0].text, "what is wrong, and not what the agent says"
    assert SAID not in outcome.headline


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
    assert _is_stated(headline, LETTER) == stated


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


def _gap(text: str) -> Gap:
    return Gap(text=text)


def _open(status: CheckStatus) -> PlannedCheck:
    return cast(
        "PlannedCheck",
        SimpleNamespace(status=status, row=None, subject=SimpleNamespace(clause=None)),
    )


def test_a_partial_result_begins_with_its_heaviest_gap() -> None:
    failed = [_open(CheckStatus.FAILED)] * 3
    gaps = [_gap("The total is “wrong.”"), _gap("B is missing."), _gap("C is missing.")]
    partial = JobStatus.PARTIAL
    said = headline(partial, failed, [], gaps, 0, SAID)
    assert said == "The total is “wrong”, and 2 more things are open."
    assert headline(partial, failed, [], gaps[:2], 0).endswith(", and 1 more thing is open.")
    assert headline(partial, failed, [], gaps[:1], 0) == "The total is “wrong.”"


def test_work_that_only_has_to_be_looked_at_again_is_not_called_wrong() -> None:
    stale = [_open(CheckStatus.STALE)]
    said = headline(JobStatus.PARTIAL, stale, [], [_gap("It was not looked at.")], 0, SAID)
    assert said == "Partial: 1 check not made"
