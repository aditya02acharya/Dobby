"""Telling an agent what people did, however much else has happened."""

from dobby.engine import news
from dobby.engine.agents import lead_strand
from dobby.engine.assembly import build_kit
from dobby.engine.kit import Hold
from dobby.store.tables import MessageRow

from .harness import Engine

_MORE_THAN_A_PAGE = 620


async def test_what_a_person_did_is_not_lost_behind_a_long_step(engine: Engine) -> None:
    """Three assistants bring hundreds of events in one step. The agent handed in its work without
    having heard what the person changed after them."""
    kit = build_kit(engine.services)
    job_id = await engine.add_job()
    lease = await kit.leases.claim(1)
    assert lease is not None
    hold = Hold(kit, lease)
    strand = await lead_strand(hold)
    async with hold.write() as (session, _):
        for _ in range(_MORE_THAN_A_PAGE):
            await kit.events.append(session, job_id, "tool.started", {})
        await kit.events.append(session, job_id, "limits.changed", {}, engine.owner.name)
    await news.pass_on(hold, strand.id)
    async with hold.write() as (session, job):
        messages = await engine.rows(MessageRow, job.id)
    assert any("changed the limits" in str(each.raw) for each in messages)
