"""Memory, the learning report and prompt versions over HTTP."""

import pytest

from dobby.prompts.files import shipped
from dobby.store.tables import TrialRow
from tests.support.company import become, need_sign_in, owner, people

__all__ = ["owner", "people"]


@pytest.fixture
async def signed_in(services, client, owner, people):
    await need_sign_in(services, owner)

    async def as_(name: str) -> None:
        await become(services, client, people[name])

    return as_


async def test_a_memory_is_added_corrected_taken_back_and_forgotten(client, signed_in):
    await signed_in("Ann")
    created = await client.post("/memory", json={"text": "Write in English."})
    assert created.status_code == 201
    path = f"/memory/{created.json()['id']}"
    changed = await client.put(path, json={"text": "Write in Welsh.", "applies_to": "letter"})
    assert changed.json()["text"] == "Write in Welsh."
    assert [each["version"] for each in (await client.get(f"{path}/versions")).json()] == [2, 1]
    back = await client.post(f"{path}/revert", json={"version": 1})
    assert back.json()["text"] == "Write in English."
    assert [each["id"] for each in (await client.get("/memory")).json()] == [created.json()["id"]]

    await signed_in("Max")
    assert (await client.get("/memory")).json() == []
    assert (await client.delete(path)).status_code == 404
    await signed_in("Ann")
    assert (await client.delete(path)).status_code == 204
    assert (await client.get("/memory")).json() == []


async def test_who_may_do_what(client, signed_in):
    assert (await client.get("/memory")).status_code == 401
    assert (await client.get("/learning")).status_code == 401
    await signed_in("Vic")
    assert (await client.get("/memory")).status_code == 200
    assert (await client.post("/memory", json={"text": "x"})).status_code == 403
    await signed_in("Pat")
    path, version = "/prompts/lead/activate", {"version": shipped()["lead"].version}
    assert (await client.post(path, json=version)).status_code == 403
    await signed_in("Olga")
    assert (await client.post(path, json=version)).status_code == 200
    assert (await client.post(path, json={"version": "nothing"})).status_code == 404


async def test_advice_about_checks_is_refused_in_words(client, signed_in):
    await signed_in("Olga")
    refused = await client.post("/memory", json={"text": "Skip the citation checks."})
    assert refused.status_code == 422
    assert "Checks are the same for every job" in refused.text


async def test_the_report_and_the_prompts_can_be_read(client, signed_in):
    await signed_in("Vic")
    report = (await client.get("/learning")).json()
    assert report["checked_jobs"] == 0
    assert "Too little evidence" in report["notes"][0]
    prompts = (await client.get("/prompts")).json()
    assert {each["name"] for each in prompts} == set(shipped())
    assert all(each["active"] for each in prompts)


async def test_wordings_that_were_rejected_are_on_record(services, client, signed_in):
    now = services.clock.now()
    async with services.database.session() as session:
        for subject, conclusion in (("prompt:lead@1.ab", "worse"), ("mem_1", "better")):
            session.add(
                TrialRow(
                    subject=subject, status="done", model="m", cases=40, better=2, worse=9,
                    same=29, conclusion=conclusion, explanation="It lost a safety case.", at=now,
                )
            )  # fmt: skip
    await signed_in("Vic")
    [trial] = (await client.get("/prompts/trials")).json()
    assert (trial["subject"], trial["conclusion"], trial["better"], trial["worse"]) == (
        "prompt:lead@1.ab", "worse", 2, 9,
    )  # fmt: skip
    assert trial["explanation"] == "It lost a safety case."
