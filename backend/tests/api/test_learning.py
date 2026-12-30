"""What is kept for later jobs, the learning report and prompt versions over HTTP."""

import pytest

from dobby.contract import KeptAbout
from dobby.prompts.files import shipped
from dobby.store.tables import SuggestionRow, TrialRow
from tests.support.company import add_job, become, need_sign_in, owner, people

__all__ = ["owner", "people"]


@pytest.fixture
async def signed_in(services, client, owner, people):
    await need_sign_in(services, owner)

    async def as_(name: str) -> None:
        await become(services, client, people[name])

    return as_


async def test_a_sentence_is_kept_corrected_taken_back_and_forgotten(client, signed_in):
    await signed_in("Ann")
    created = await client.post("/kept", json={"text": "Write in English."})
    assert created.status_code == 201
    path = f"/kept/{created.json()['id']}"
    changed = await client.put(path, json={"text": "Write in Welsh.", "kinds": ["document"]})
    assert (changed.json()["text"], changed.json()["kinds"]) == ("Write in Welsh.", ["document"])
    assert [each["version"] for each in (await client.get(f"{path}/versions")).json()] == [2, 1]
    back = await client.post(f"{path}/revert", json={"version": 1})
    assert back.json()["text"] == "Write in English."
    assert [each["id"] for each in (await client.get("/kept")).json()] == [created.json()["id"]]

    await signed_in("Max")
    assert (await client.get("/kept")).json() == []
    assert (await client.delete(path)).status_code == 404
    await signed_in("Ann")
    assert (await client.delete(path)).status_code == 204
    assert (await client.get("/kept")).json() == []


async def test_an_offer_goes_to_an_owner(client, signed_in):
    await signed_in("Pat")
    write = {"text": "Name the photographer.", "kinds": ["design"]}  # no task fits, so no model
    path = f"/kept/{(await client.post('/kept', json=write)).json()['id']}"
    offered = await client.post(f"{path}/offer")
    assert offered.status_code == 202
    assert offered.json()["trial"]["planned"] == 0
    assert (await client.post(f"{path}/share")).status_code == 403
    await signed_in("Olga")
    assert (await client.post(f"{path}/share")).json()["everybody"] is True
    await signed_in("Max")
    assert [each["text"] for each in (await client.get("/kept")).json()] == [write["text"]]
    await signed_in("Olga")
    assert (await client.delete(f"{path}/share")).json()["yours"] is True


async def test_a_suggestion_is_answered_once(services, client, signed_in, people):
    job = await add_job(services, people["Ann"])
    async with services.database.session() as session:
        session.add(
            SuggestionRow(
                person_id=people["Ann"].id, job_id=job.id, text="Write in English.", words="x",
                about=KeptAbout.RESULT, made_by="learn@1", at=services.clock.now(),
            )
        )  # fmt: skip
    await signed_in("Ann")
    assert (await client.get(f"/jobs/{job.id}")).json()["suggestion"]["text"] == "Write in English."
    path = f"/jobs/{job.id}/suggestion"
    assert (await client.post(path, json={"keep": True})).status_code == 204
    assert (await client.post(path, json={"keep": True})).status_code == 404
    [kept] = (await client.get("/kept")).json()
    assert (kept["suggested"], kept["job_id"]) == (True, job.id)


async def test_who_may_do_what(client, signed_in):
    assert (await client.get("/kept")).status_code == 401
    assert (await client.get("/learning")).status_code == 401
    await signed_in("Vic")
    assert (await client.get("/kept")).status_code == 200
    assert (await client.post("/kept", json={"text": "Short."})).status_code == 403
    await signed_in("Pat")
    path, version = "/prompts/lead/activate", {"version": shipped()["lead"].version}
    assert (await client.post(path, json=version)).status_code == 403
    await signed_in("Olga")
    assert (await client.post(path, json=version)).status_code == 200
    assert (await client.post(path, json={"version": "nothing"})).status_code == 404


async def test_a_password_is_refused_in_words(client, signed_in):
    await signed_in("Olga")
    key = "sk-ant-api03-Abcdefghijklmnopqrstuvwxyz0123456789AbCdEfGh"
    refused = await client.post("/kept", json={"text": f"The key is {key}"})
    assert refused.status_code == 422
    assert "Leave it out" in refused.text
    assert key not in refused.text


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
        for subject, conclusion in (("prompt:lead@1.ab", "worse"), ("kpt_1", "better")):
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
