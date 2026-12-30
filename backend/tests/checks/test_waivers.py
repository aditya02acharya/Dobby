"""People accept gaps. Nobody else does, and only for the work as they saw it."""

import pytest

from dobby.contract import Check, CheckStatus, JobStatus, Phase, Role
from dobby.core.errors import Conflict, DobbyError, Invalid
from dobby.store.tables import CheckRow

from .reviewer import ScriptedReviewer, reject
from .world import World


@pytest.fixture
async def failing(world: World, reviewer: ScriptedReviewer) -> Check:
    reviewer.clause = lambda clause, content: (
        reject("No delivery date is given.") if clause == "Gives a date" else _met(content)
    )
    await world.job(clauses=["Gives a date"])
    await world.deliver("We like the first supplier best of all.\n", filename="letter.txt")
    outcome = await world.decide()
    assert outcome.status == JobStatus.PARTIAL
    return (await world.now())["requirement_met"]


def _met(content: str) -> dict[str, str]:
    return {"seen": "It does.", "quote": content.strip(), "verdict": "met", "missing": ""}


async def test_waiving_the_last_gap_completes_a_finished_job(world: World, failing: Check) -> None:
    waived = await world.checks.waive(
        world.job_id, failing.id, "We agree it by phone.", world.owner
    )
    assert waived.status == CheckStatus.WAIVED
    assert waived.waived_by == world.owner.name
    outcome = await world.gate.preview(world.job_id)
    assert outcome.status == JobStatus.COMPLETE
    assert outcome.headline == "Complete, with 1 gap accepted by a person"
    assert any("We agree it by phone." in each for each in outcome.disclosures)
    assert (await world.row()).status == JobStatus.COMPLETE


async def test_a_waiver_ends_when_the_work_changes(world: World, failing: Check) -> None:
    await world.checks.waive(world.job_id, failing.id, "We agree it by phone.", world.owner)
    await world.deliver("We like the second supplier best of all.\n", filename="letter.txt")
    assert (await world.now())["requirement_met"].status == CheckStatus.STALE
    assert (await world.run())["requirement_met"].status == CheckStatus.FAILED


async def test_a_waiver_without_a_person_is_none(world: World, failing: Check) -> None:
    await world.change(CheckRow, failing.id, status=CheckStatus.WAIVED)
    assert (await world.gate.preview(world.job_id)).status == JobStatus.PARTIAL


async def test_a_stranger_cannot_waive(world: World, failing: Check) -> None:
    stranger = world.owner.model_copy(
        update={"id": "per_stranger", "name": "Stranger", "role": Role.MEMBER}
    )
    with pytest.raises(DobbyError):
        await world.checks.waive(world.job_id, failing.id, "Looks fine to me", stranger)
    assert (await world.now())["requirement_met"].status == CheckStatus.FAILED


async def test_a_reason_is_needed(world: World, failing: Check) -> None:
    with pytest.raises(Invalid):
        await world.checks.waive(world.job_id, failing.id, " ... ", world.owner)


async def test_a_passed_check_has_nothing_to_waive(world: World, failing: Check) -> None:
    passed = (await world.now())["file_opens"]
    with pytest.raises(Conflict):
        await world.checks.waive(world.job_id, passed.id, "To be safe", world.owner)


async def test_checks_are_accepted_together_or_not_at_all(world: World, failing: Check) -> None:
    passed = (await world.now())["file_opens"]
    with pytest.raises(Conflict):
        await world.checks.waive(
            world.job_id, failing.id, "By phone.", world.owner, also=[passed.id]
        )
    assert (await world.now())["requirement_met"].status == CheckStatus.FAILED


async def test_rerun_sends_a_finished_job_back_to_checking(
    world: World, reviewer: ScriptedReviewer, failing: Check
) -> None:
    again = await world.checks.rerun(world.job_id, failing.id, world.owner)
    assert again.status == CheckStatus.NOT_RUN
    job = await world.row()
    assert (job.status, job.phase) == (JobStatus.QUEUED, Phase.CHECK)
    reviewer.clause = lambda _, content: _met(content)
    assert (await world.run())["requirement_met"].status == CheckStatus.PASSED
