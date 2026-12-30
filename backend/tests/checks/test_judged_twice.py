"""Work that comes back unchanged is judged once more, and never a third time."""

import pytest
from sqlalchemy import delete

from dobby.contract import CheckStatus, JobStatus
from dobby.store.tables import BriefRow

from .reviewer import ScriptedReviewer, reject
from .world import World

LETTER = "# Offer\n\nWe recommend the first supplier because its price is lower.\n"
CLAUSE = "Names one supplier"


@pytest.fixture
async def failed(world: World, reviewer: ScriptedReviewer) -> str:
    """The id of the check that a reviewer failed."""
    await world.job("Recommend a supplier.", [CLAUSE])
    await world.deliver(LETTER, filename="letter.txt")
    _says(reviewer, "It names nobody.")
    checks = await world.run()
    assert checks["requirement_met"].status == CheckStatus.FAILED
    return checks["requirement_met"].id


def _says(reviewer: ScriptedReviewer, fault: str) -> None:
    """About the one line. Everything else is fine."""
    line = LETTER.splitlines()[2]
    fine = {"seen": "Line 3.", "quote": line, "verdict": "met", "missing": ""}
    reviewer.clause = lambda clause, _: reject(fault) if fault and clause == CLAUSE else fine


async def test_the_same_verdict_twice_stands(world, reviewer, failed) -> None:
    _says(reviewer, "Nobody is named here.")
    await world.checks.run(world.job_id, again={failed})
    check = (await world.now())["requirement_met"]
    assert (check.status, check.judged_again) == (CheckStatus.FAILED, True)
    asked = len(reviewer.requests)
    await world.run()
    assert len(reviewer.requests) == asked


async def test_two_verdicts_are_no_verdict(world, reviewer, failed) -> None:
    _says(reviewer, "")
    await world.checks.run(world.job_id, again={failed})
    check = (await world.now())["requirement_met"]
    assert (check.status, check.judged_again) == (CheckStatus.COULD_NOT_RUN, True)
    assert check.summary.startswith("Two readings came to different answers.")
    assert "It names nobody." in check.summary
    asked = len(reviewer.requests)
    outcome = await world.decide()
    assert len(reviewer.requests) == asked, "nobody asks until one of them says yes"
    assert outcome.status == JobStatus.PARTIAL
    [gap] = [each for each in outcome.gaps if each.clause_id]
    assert "accepts it" in gap.resolution


async def test_other_work_is_judged_as_if_for_the_first_time(world, reviewer, failed) -> None:
    _says(reviewer, "")
    await world.checks.run(world.job_id, again={failed})
    await world.deliver(LETTER + "\nIt is the first one.\n", filename="letter.txt")
    checks = await world.run()
    assert checks["requirement_met"].status == CheckStatus.PASSED
    assert not checks["requirement_met"].judged_again


async def test_a_person_can_have_it_judged_a_third_time(world, reviewer, failed) -> None:
    _says(reviewer, "")
    await world.checks.run(world.job_id, again={failed})
    await world.checks.rerun(world.job_id, failed, world.owner)
    assert (await world.run())["requirement_met"].status == CheckStatus.PASSED


async def test_an_empty_brief_and_none_are_the_same_work(world, reviewer) -> None:
    """Going back from a round that wrote one to a short answer must not pay for a second look."""
    await world.job("Recommend a supplier.", [CLAUSE])
    await world.deliver(LETTER, filename="letter.txt")
    await world.run()
    asked = len(reviewer.requests)
    async with world.services.database.session() as session:
        await session.execute(delete(BriefRow))
    await world.run()
    assert asked
    assert len(reviewer.requests) == asked
