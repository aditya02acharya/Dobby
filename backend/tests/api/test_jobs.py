"""What the routes add to the services: headers, paging and the shape of answers."""

from dobby.contract import JobStatus
from tests.support.company import OTHER_MODEL, add_job, model, owner, people

__all__ = ["model", "owner", "people"]


async def test_sending_a_request_twice_starts_one_job(client, model):
    header = {"Idempotency-Key": "k1"}
    first = await client.post("/jobs", json={"request": "Compare."}, headers=header)
    second = await client.post("/jobs", json={"request": "Compare."}, headers=header)
    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json()["id"] == second.json()["id"]
    assert len((await client.get("/jobs")).json()) == 1


async def test_what_is_wrong_is_said_field_by_field(client, model):
    wanted = {"request": "Compare.", "limits": {"deadline_at": "2020-01-01T00:00:00Z"}}
    answer = await client.post("/jobs", json=wanted)
    assert answer.status_code == 422
    [problem] = answer.json()["error"]["detail"]["problems"]
    assert problem["field"] == "deadline_at"


async def test_the_trace_can_be_replayed_in_pages(services, client, people, model):
    job = await add_job(services, people["Ann"])
    async with services.database.session() as session:
        for number in range(5):
            await services.events.append(session, job.id, "milestone", {"n": number})
        await services.events.append(session, None, "settings.changed", {})
    read: list[int] = []
    after = 0
    while page := (
        await client.get(f"/jobs/{job.id}/trace", params={"after": after, "limit": 2})
    ).json():
        read += [event["data"]["n"] for event in page]
        after = page[-1]["seq"]
    assert read == list(range(5))


async def test_the_list_is_filtered_and_paged(services, client, people, model):
    rows = [await add_job(services, people["Ann"], title=f"Fares {n}") for n in range(3)]
    found = await client.get("/jobs", params={"q": "fares", "status": ["queued"], "limit": 2})
    assert [card["id"] for card in found.json()] == [rows[2].id, rows[1].id]
    rest = await client.get("/jobs", params={"q": "fares", "before": rows[1].id})
    assert [card["id"] for card in rest.json()] == [rows[0].id]
    assert (await client.get("/jobs", params={"status": "finished"})).status_code == 422


async def test_changing_the_model_returns_the_job_with_the_reasons(services, client, people, model):
    job = await add_job(services, people["Ann"])
    answer = await client.patch(f"/jobs/{job.id}/model", json={"model": OTHER_MODEL})
    changed = answer.json()
    assert changed["model"] == OTHER_MODEL
    assert changed["review_model"] == OTHER_MODEL, "the same model judges, as nobody chose another"
    assert "Gateway B instead of Gateway A" in changed["decisions"][0]["rationale"]


async def test_an_empty_key_is_no_key(client, model):
    header = {"Idempotency-Key": ""}
    answers = [
        await client.post("/jobs", json={"request": "Compare."}, headers=header) for _ in range(2)
    ]
    assert [answer.status_code for answer in answers] == [201, 201]
    assert len((await client.get("/jobs")).json()) == 2


async def test_amounts_beyond_reason_are_refused(client, model):
    for limits in ({"working_minutes": 10**30}, {"freshness_days": 10**9}):
        answer = await client.post("/jobs", json={"request": "Compare.", "limits": limits})
        assert answer.status_code == 422


async def test_people_of_a_job_are_named_by_id_after_it_began(services, client, people, model):
    job = await add_job(services, people["Olga"])
    wanted = {"viewers": [people["Vic"].id], "approvers": [people["Pat"].id]}
    changed = await client.put(f"/jobs/{job.id}/people", json=wanted)
    assert changed.status_code == 200, changed.text
    assert (changed.json()["viewers"], changed.json()["approvers"]) == (["Vic"], ["Pat"])
    unknown = await client.put(f"/jobs/{job.id}/people", json={"viewers": ["per_nobody"]})
    assert unknown.json()["error"]["detail"]["person_ids"] == ["per_nobody"]


async def test_removing_a_person_can_hand_their_work_to_another(services, client, people, model):
    job = await add_job(services, people["Ann"])
    ann, max_ = people["Ann"].id, people["Max"].id
    assert (await client.delete(f"/people/{ann}", params={"successor": max_})).status_code == 204
    assert (await client.get(f"/jobs/{job.id}")).json()["requested_by"] == "Max"


async def test_the_desk_is_marked_as_seen_up_to_when_it_was_read(services, client, people, model):
    read_at = (await client.get("/desk")).json()["at"]
    services.clock.advance(600)
    ended = {"status": JobStatus.COMPLETE, "finished_at": services.clock.now()}
    await add_job(services, people["Ann"], **ended)
    desk = await client.post("/desk/seen", params={"at": read_at})
    assert desk.status_code == 200, desk.text
    assert [card["unread"] for card in desk.json()["finished"]] == [True]
    desk = await client.post("/desk/seen", params={"at": desk.json()["at"]})
    assert [card["unread"] for card in desk.json()["finished"]] == [False]
