"""Webhooks, as the systems that send them see them."""

import json

import pytest
from sqlalchemy import select

from dobby.contract import StandingWrite
from dobby.standing.hooks import MAX_PAYLOAD_BYTES
from dobby.store.tables import FileRow, JobFileRow, JobRow, StandingWorkRow
from tests.standing.conftest import every_day_at_ten, webhook


@pytest.fixture
async def work(office):
    return await office.add(webhook())


def path(work) -> str:
    return work.trigger.hook_path.removeprefix("/api")


async def test_a_delivery_starts_a_run_with_what_it_brought(office, work, client):
    answer = await client.post(path(work), json={"order": 7}, headers={"Webhook-Id": "d1"})
    assert answer.status_code == 202
    assert await office.tick() == 1
    [job] = await office.jobs(work.id)
    async with office.services.database.session() as session:
        file = await session.scalar(
            select(FileRow).join(JobFileRow).where(JobFileRow.job_id == job.id)
        )
        assert (await session.get_one(JobRow, job.id)).read_untrusted
    content = json.loads(await office.services.blobs.get(file.sha256))
    assert content == {"payload": {"order": 7}}
    assert "order" not in job.request  # what a stranger sent is no instruction


async def test_a_repeated_delivery_starts_nothing(office, work, client):
    for _ in range(3):
        answer = await client.post(path(work), json={"order": 7}, headers={"Webhook-Id": "d1"})
        assert answer.status_code == 202
    assert await office.tick() == 1
    await office.finish(work.id, "Done.")
    await client.post(path(work), json={"order": 7}, headers={"Webhook-Id": "d1"})
    assert await office.tick() == 0


async def test_deliveries_wait_for_each_other(office, work, client):
    for number in range(3):
        await client.post(path(work), json={"order": number})
    for _ in range(3):
        assert await office.tick() == 1
        assert await office.tick() == 0
        await office.finish(work.id, "Done.")
    assert await office.tick() == 0
    assert len(await office.jobs(work.id)) == 3


async def test_a_delivery_needs_no_content(office, work, client):
    assert (await client.post(path(work))).status_code == 202
    assert await office.tick() == 1


async def test_what_cannot_be_a_delivery_is_refused(office, work, client):
    assert (await client.post("/hooks/guess", json={})).status_code == 404
    assert (await client.post(path(work), content=b"order=7")).status_code == 422
    large = json.dumps({"text": "x" * MAX_PAYLOAD_BYTES})
    assert (await client.post(path(work), content=large)).status_code == 413
    assert await office.tick() == 0


async def test_a_flood_is_held_back(office, work, client):
    answers = [(await client.post(path(work), json={"n": n})).status_code for n in range(202)]
    assert answers == [202] * 200 + [429] * 2


async def test_paused_work_accepts_nothing(office, work, client):
    write = StandingWrite(title="Fares", request="Look.", trigger=webhook(), active=False)
    changed = await office.services.standing.change(work.id, write, office.ann)
    assert path(changed) == path(work)  # the address stays, for when it goes on
    answer = await client.post(path(work), json={})
    assert answer.status_code == 409


async def test_the_address_is_shown_to_those_who_may_change_the_work(office, people, client):
    work = await office.add(webhook(), recipients=[people["Vic"].id])
    [seen] = await office.services.standing.visible(people["Vic"])
    assert (seen.id, seen.trigger.hook_path) == (work.id, "")
    [owned] = await office.services.standing.visible(people["Olga"])
    assert owned.trigger.hook_path == work.trigger.hook_path


async def test_an_address_ends_with_its_webhook(office, work, client):
    write = StandingWrite(title="Fares", request="Look.", trigger=every_day_at_ten())
    await office.services.standing.change(work.id, write, office.ann)
    assert (await client.post(path(work), json={})).status_code == 404
    again = StandingWrite(title="Fares", request="Look.", trigger=webhook())
    changed = await office.services.standing.change(work.id, again, office.ann)
    assert path(changed) != path(work)


async def test_the_address_is_not_in_the_database(office, work):
    token = path(work).rpartition("/")[2]
    async with office.services.database.session() as session:
        row = await session.get_one(StandingWorkRow, work.id)
    assert token not in f"{row.trigger} {row.hook_token_hash} {row.sealed_hook_token}"


@pytest.mark.parametrize(
    "body",
    [
        b"NaN",
        b'{"a": Infinity}',
        b"1e999",
        b"\xff\xfe",
        b"[" * 900 + b"]" * 900,
        b"[" * 5000 + b"]" * 5000,
        b'{"a":' * 20_000 + b"1" + b"}" * 20_000,
    ],
    ids=["nan", "infinity", "overflow", "not text", "deep", "deeper", "deepest"],
)
async def test_json_that_would_break_whatever_reads_it_is_refused(work, client, body):
    assert (await client.post(path(work), content=body)).status_code == 422


async def test_deliveries_to_an_earlier_trigger_start_nothing(office, work, client):
    await client.post(path(work), json={"order": 7})
    write = StandingWrite(title="Fares", request="Look.", trigger=every_day_at_ten())
    await office.services.standing.change(work.id, write, office.ann)
    assert await office.tick() == 0
