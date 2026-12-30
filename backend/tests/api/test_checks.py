import pytest

from dobby.contract import CheckStatus, DeliverableKind, JobMode, JobStatus, Phase, Role
from dobby.store.tables import CheckRow, JobRow
from tests.support.rows import job_row
from tests.support.sign_in import act_as_new_person


@pytest.fixture
async def job(services) -> str:
    """A finished job whose reviews could not be made, because it has no usable model."""
    async with services.database.session() as session:
        row = job_row(mode=JobMode.DIRECT, status=JobStatus.RUNNING, phase=Phase.CHECK)
        session.add(row)
    new = await services.deliverables.create(row.id, DeliverableKind.ANSWER, "Answer", "a.md")
    await services.deliverables.write(row.id, new.id, b"A purchase order is a written request.\n")
    await services.checks.run(row.id)
    outcome = await services.gate.decide(row.id)
    assert outcome.status == JobStatus.PARTIAL
    return row.id


async def open_check(services, job):
    checks = await services.checks.list(job)
    return next(each for each in checks if each.status == CheckStatus.COULD_NOT_RUN)


async def test_accepting_a_gap(client, services, job):
    check = await open_check(services, job)
    url = f"/jobs/{job}/checks/{check.id}/waive"
    assert (await client.post(url, json={"reason": ""})).status_code == 422
    accepted = await client.post(url, json={"reason": "I read it myself."})
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "waived"
    assert accepted.json()["waived_reason"] == "I read it myself."
    left = [each for each in await services.checks.list(job) if each.status != CheckStatus.PASSED]
    for each in left:
        if each.status != CheckStatus.WAIVED:
            path = f"/jobs/{job}/checks/{each.id}/waive"
            assert (await client.post(path, json={"reason": "I read it."})).status_code == 200
    async with services.database.session() as session:
        assert (await session.get_one(JobRow, job)).status == JobStatus.COMPLETE


async def test_asking_for_a_check_again(client, services, job):
    check = await open_check(services, job)
    again = await client.post(f"/jobs/{job}/checks/{check.id}/rerun")
    assert again.status_code == 200
    assert again.json()["status"] == "not_run"
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job)
        assert (row.status, row.phase) == (JobStatus.QUEUED, Phase.CHECK)


async def test_only_checks_of_this_job(client, services, job):
    missing = await client.post(f"/jobs/{job}/checks/chk_none/waive", json={"reason": "I say so"})
    assert missing.status_code == 404


async def test_others_can_neither_waive_nor_rerun(client, services, job):
    check = await open_check(services, job)
    await act_as_new_person(client, services.people, Role.MEMBER)
    for call, body in (("waive", {"reason": "Fine by me"}), ("rerun", None)):
        response = await client.post(f"/jobs/{job}/checks/{check.id}/{call}", json=body)
        assert response.status_code in {403, 404}
    async with services.database.session() as session:
        row = await session.get_one(CheckRow, check.id)
        assert row.status == CheckStatus.COULD_NOT_RUN


async def test_an_edit_of_a_finished_job_reopens_the_question(client, services, job):
    for each in await services.checks.list(job):
        if each.status != CheckStatus.PASSED:
            path = f"/jobs/{job}/checks/{each.id}/waive"
            await client.post(path, json={"reason": "I read it."})
    [answer] = await services.deliverables.of_job(job)
    edit = {"text": "A purchase order is a contract.\n", "base_version": answer.current_version}
    edited = await client.post(f"/jobs/{job}/deliverables/{answer.id}/versions", json=edit)
    assert edited.status_code == 201
    async with services.database.session() as session:
        assert (await session.get_one(JobRow, job)).status == JobStatus.PARTIAL
