import pytest

from dobby.contract import ActionStatus, Role
from dobby.store.tables import ActionRow, JobGrantRow
from tests.support.rows import job_row
from tests.support.sign_in import act_as_new_person

REQUEST = {"method": "POST", "url": "https://api.example.com/orders", "body": {"item": 7}}


@pytest.fixture
async def job(services) -> str:
    async with services.database.session() as session:
        row = job_row()
        session.add(row)
    return row.id


@pytest.fixture
async def action(services, job):
    return await services.actions.propose(job, "web_request", REQUEST, reason="To order it")


def path(action, job, what="decision"):
    return f"/jobs/{job}/actions/{action.id}/{what}"


async def test_a_person_decides_on_what_they_saw(client, services, action, job):
    stale = {"approve": True, "fingerprint": "0" * 64}
    refused = await client.post(path(action, job), json=stale)
    assert refused.status_code == 409
    assert refused.json()["error"]["detail"] == {"fingerprint": action.fingerprint}

    decision = {"approve": True, "fingerprint": action.fingerprint, "guidance": "Go"}
    decided = await client.post(path(action, job), json=decision)
    assert decided.status_code == 200
    assert (decided.json()["status"], decided.json()["guidance"]) == ("approved", "Go")
    assert await services.actions.ready(job) == [action.id]


async def test_an_action_is_reached_through_its_own_job_only(client, services, action):
    async with services.database.session() as session:
        other = job_row()
        session.add(other)
    decision = {"approve": True, "fingerprint": action.fingerprint}
    assert (await client.post(path(action, other.id), json=decision)).status_code == 404
    missing = f"/jobs/{other.id}/actions/act_none/decision"
    assert (await client.post(missing, json=decision)).status_code == 404


async def test_a_person_says_what_became_of_it(client, services, action, job):
    resolution = {"happened": True, "note": "I saw the order."}
    assert (await client.post(path(action, job, "resolve"), json=resolution)).status_code == 409
    async with services.database.session() as session:
        (await session.get_one(ActionRow, action.id)).status = ActionStatus.UNKNOWN
    settled = await client.post(path(action, job, "resolve"), json=resolution)
    assert settled.status_code == 200
    assert settled.json()["status"] == "confirmed"
    assert "I saw the order." in settled.json()["receipt"]


@pytest.mark.parametrize(
    ("role", "granted", "expected"),
    [
        (Role.APPROVER, True, 200),
        (Role.MEMBER, True, 403),  # may see the job, not approve
        (Role.APPROVER, False, 404),  # may not even know that the job exists
    ],
)
async def test_who_may_decide(client, services, action, job, role, granted, expected):
    person = await act_as_new_person(client, services.people, role)
    if granted:
        async with services.database.session() as session:
            grant = JobGrantRow(job_id=job, person_id=person.id, can_approve=role != Role.MEMBER)
            session.add(grant)
    decision = {"approve": False, "fingerprint": action.fingerprint}
    assert (await client.post(path(action, job), json=decision)).status_code == expected
