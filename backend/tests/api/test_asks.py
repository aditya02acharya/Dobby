"""What a person decides about a result, over the routes that the page calls."""

import pytest

from dobby.contract import DeliverableKind, JobStatus, Phase
from dobby.store.tables import JobGrantRow, JobRow
from tests.support.company import add_job, become, model, need_sign_in, owner, people

__all__ = ["model", "owner", "people"]


@pytest.fixture
async def ended(services, people, model, clock) -> str:
    """Ann's job, which ended without a line in its brief. Vic may read it."""
    job = await add_job(services, people["Ann"], status=JobStatus.RUNNING, phase=Phase.WORK)
    async with services.database.session() as session:
        session.add(JobGrantRow(job_id=job.id, person_id=people["Vic"].id))
    new = await services.deliverables.create(job.id, DeliverableKind.DOCUMENT, "Offer", "offer.md")
    await services.deliverables.write(job.id, new.id, b"# Offer\n\nIt costs 9 pounds.\n")
    await services.gate.decide(job.id)
    clock.advance(60)
    return job.id


async def _asked(client, job: str) -> dict:
    [question] = (await client.get(f"/jobs/{job}")).json()["outcome"]["digest"]["asks"]
    return question


async def test_a_question_is_answered_taken_back_and_answered_again(client, ended):
    question = await _asked(client, ended)
    url = f"/jobs/{ended}/asks/{question['id']}/answer"
    for _ in range(2):
        answered = await client.post(url, json={"words": "A price in pounds."})
        assert answered.status_code == 200, answered.text
        [now] = answered.json()["outcome"]["digest"]["asks"]
        assert now["given"]["words"] == "A price in pounds."
        taken_back = await client.delete(url)
        assert taken_back.status_code == 200, taken_back.text
        [now] = taken_back.json()["outcome"]["digest"]["asks"]
        assert (now["id"], now["given"]) == (question["id"], None)
    assert (await client.delete(url)).status_code == 200, "pressed twice"
    unknown = f"/jobs/{ended}/asks/ask_0/answer"
    assert (await client.delete(unknown)).status_code == 409


async def test_the_changes_start_once(client, services, ended):
    question = await _asked(client, ended)
    url = f"/jobs/{ended}/asks/{question['id']}/answer"
    assert (await client.post(url, json={"words": "Take 8 pounds."})).status_code == 200
    first = await client.post(f"/jobs/{ended}/changes", json={})
    again = await client.post(f"/jobs/{ended}/changes", json={})
    assert (first.status_code, again.status_code) == (201, 201)
    assert first.json()["id"] == again.json()["id"]
    assert "Take 8 pounds." in first.json()["text"]
    async with services.database.session() as session:
        row = await session.get_one(JobRow, ended)
        assert (row.status, row.round) == (JobStatus.QUEUED, 2)
    assert (await client.post(url, json={"answer": 0})).status_code == 409


async def test_what_was_not_asked_cannot_be_answered(client, ended):
    question = await _asked(client, ended)
    here = f"/jobs/{ended}/asks"
    assert (await client.post(f"{here}/ask_none/answer", json={"answer": 0})).status_code == 409
    assert (await client.post(f"{here}/{question['id']}/answer", json={})).status_code == 422
    assert (
        await client.post("/jobs/job_none/asks/ask_none/answer", json={"answer": 0})
    ).status_code == 404


async def test_who_may_only_read_can_decide_nothing(client, services, people, owner, ended):
    question = await _asked(client, ended)
    url = f"/jobs/{ended}/asks/{question['id']}/answer"
    await need_sign_in(services, owner)
    await become(services, client, people["Vic"])
    assert (await client.post(url, json={"answer": 0})).status_code == 403
    assert (await client.delete(url)).status_code == 403
    assert (await client.post(f"/jobs/{ended}/changes", json={})).status_code == 403
