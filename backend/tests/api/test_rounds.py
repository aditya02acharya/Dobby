"""Rounds and instructions over HTTP: who may read, who may change, and what comes back."""

import pytest

from dobby.contract import ConflictPosition, JobStatus, Phase
from dobby.store.tables import JobGrantRow, JobRow
from tests.support.company import add_job, become, model, need_sign_in, owner, people

__all__ = ["model", "owner", "people"]


@pytest.fixture
async def ended(services, people, model, clock) -> str:
    """Ann's job after its first round. Vic may read it."""
    job = await add_job(services, people["Ann"], status=JobStatus.RUNNING, phase=Phase.WORK)
    async with services.database.session() as session:
        session.add(JobGrantRow(job_id=job.id, person_id=people["Vic"].id))
    await services.gate.decide(job.id)
    clock.advance(60)
    return job.id


async def test_a_round_is_opened_with_its_terms_and_read_as_it_was(client, ended):
    wanted = {"kind": "revise", "text": "In French.", "limits": {"budget_usd": "3"}}
    answer = await client.post(f"/jobs/{ended}/commands", json=wanted)
    assert answer.status_code == 201
    assert (answer.json()["round"], answer.json()["standing"]) == (2, "in_force")
    job = (await client.get(f"/jobs/{ended}")).json()
    assert [each["status"] for each in job["rounds"]] == ["done", "open"]
    assert (job["round"], job["spend"]["limit_usd"]) == (2, "3")
    first = await client.get(f"/jobs/{ended}/rounds/1")
    assert first.status_code == 200
    assert first.json()["text"] == job["request"]
    assert (await client.get(f"/jobs/{ended}/rounds/2")).status_code == 409
    assert (await client.get(f"/jobs/{ended}/rounds/7")).status_code == 404


async def test_an_earlier_round_keeps_its_disagreements_as_they_were(
    client, services, people, model, clock
):
    job = await add_job(services, people["Ann"], status=JobStatus.RUNNING, phase=Phase.WORK)
    sides = [ConflictPosition(value="£9"), ConflictPosition(value="£8")]
    found = await services.conflicts.record(job.id, "Two prices", sides, by="agent")
    await services.gate.decide(job.id)
    clock.advance(60)
    await client.post(f"/jobs/{job.id}/commands", json={"kind": "revise", "text": "In French."})
    await services.conflicts.resolve(job.id, found.id, "The newer list counts.", by="Ann")
    [then] = (await client.get(f"/jobs/{job.id}/rounds/1")).json()["conflicts"]
    assert (then["summary"], then["resolved"]) == ("Two prices", False)
    [now] = (await client.get(f"/jobs/{job.id}")).json()["conflicts"]
    assert now["resolved"]


async def test_going_back_needs_no_words(client, services, ended, clock):
    await client.post(f"/jobs/{ended}/commands", json={"kind": "revise", "text": "In French."})
    async with services.database.session() as session:
        (await session.get_one(JobRow, ended)).status = JobStatus.RUNNING
    await services.gate.decide(ended)
    clock.advance(60)
    empty = await client.post(f"/jobs/{ended}/commands", json={"kind": "revise"})
    assert empty.status_code == 422
    back = {"kind": "revise", "from_round": 1}
    assert (await client.post(f"/jobs/{ended}/commands", json=back)).status_code == 201


async def test_a_reader_reads_and_a_stranger_does_not(client, services, owner, people, ended):
    sent = await client.post(
        f"/jobs/{ended}/commands", json={"kind": "revise", "text": "In French."}
    )
    command = f"/jobs/{ended}/commands/{sent.json()['id']}"
    await need_sign_in(services, owner)
    await become(services, client, people["Vic"])
    assert (await client.get(f"/jobs/{ended}/rounds/1")).status_code == 200
    assert (await client.patch(command, json={"withdrawn": True})).status_code == 403
    await become(services, client, people["Max"])
    assert (await client.get(f"/jobs/{ended}/rounds/1")).status_code == 404
    assert (await client.patch(command, json={"withdrawn": True})).status_code == 404
    await become(services, client, people["Ann"])
    gone = await client.patch(command, json={"withdrawn": True})
    assert (gone.status_code, gone.json()["standing"]) == (200, "withdrawn")
