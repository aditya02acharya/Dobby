"""One changed value reaches every deliverable that states it."""

import pytest

from dobby.core.errors import NotFound
from tests.support.buses import Desk


async def test_a_changed_fact_marks_what_depends_on_it(desk: Desk) -> None:
    facts, job = desk.services.facts, desk.job.id
    report = await desk.deliver("The total is 412,000 euros.")
    letter = await desk.deliver("Dear all, thank you.", "letter.md")

    await facts.record(job, "total cost", "412,000", unit="euros", claim_number=1)
    changed = await facts.record(job, "total  cost", "431,000")

    stale = {row.id: row.stale_reason for row in await desk.services.deliverables.of_job(job)}
    assert changed.deliverable_ids == [report]
    assert changed.unit == "euros"
    assert "from 412,000 to 431,000" in (stale[report] or "")
    assert not stale[letter]


async def test_a_new_version_is_fresh_only_with_the_new_value(desk: Desk) -> None:
    facts, job = desk.services.facts, desk.job.id
    await desk.deliver("The total is 412,000 euros.")
    await facts.record(job, "total cost", "412,000")
    await facts.record(job, "total cost", "431,000")

    await desk.deliver("The total comes to 412,000 euros.")
    [stale] = await desk.services.deliverables.of_job(job)
    await desk.deliver("The total is 431,000 euros.")
    [fresh] = await desk.services.deliverables.of_job(job)

    assert "412,000" in (stale.stale_reason or "")
    assert not fresh.stale_reason


async def test_where_a_value_appears(desk: Desk) -> None:
    facts, job = desk.services.facts, desk.job.id
    report = await desk.deliver("# Costs\n\nThe total is 412,000 euros.\n\nNot 1,412,000 euros.")
    await facts.record(job, "total cost", "412,000")

    [found] = await facts.occurrences(job, "total cost")

    assert (found.deliverable_id, found.version) == (report, 1)
    assert "3" in found.where
    assert found.text == "The total is 412,000 euros."
    with pytest.raises(NotFound):
        await facts.occurrences(job, "nothing")
