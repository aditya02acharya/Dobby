"""Material over the API: with a new job, a command and an answer, and while a job runs."""

import pytest
from sqlalchemy import select

from dobby.contract import FileOrigin, JobStatus
from dobby.store.tables import EventRow, JobGrantRow
from dobby.store.tables.jobs import RULES_VERSION
from tests.support.company import (
    add_job,
    become,
    model,
    need_sign_in,
    owner,
    people,
    read_job,
)
from tests.support.points import point
from tests.support.rows import job_file

__all__ = ["model", "owner", "people"]


@pytest.fixture
def upload(client):
    async def send(name: str, content: bytes) -> str:
        answer = await client.post("/files", files={"file": (name, content)})
        return answer.json()["id"]

    return send


async def test_two_files_of_one_name_are_two_items(client, model, upload):
    files = [await upload("contract.docx", content) for content in (b"first", b"second")]
    wanted = {"request": "Compare.", "materials": [{"file_id": each} for each in files]}
    job = (await client.post("/jobs", json=wanted)).json()
    listed = [(each["letter"], each["path"]) for each in job["materials"]]
    assert listed == [("A", "contract.docx"), ("B", "contract (2).docx")]
    assert [each["id"] for each in job["files"]] == files

    path = f"/jobs/{job['id']}/materials"
    assert (await client.patch(f"{path}/A", json={"removed": True})).status_code == 200
    [third] = (await client.post(path, json=[{"file_id": await upload("c.txt", b"c")}])).json()
    assert third["letter"] == "C"
    job = (await client.get(f"/jobs/{job['id']}")).json()
    assert [each["letter"] for each in job["materials"]] == ["B", "C"]


async def test_what_was_taken_out_is_closed_to_those_the_job_is_shared_with(
    services, client, people, model
) -> None:
    ann, vic = people["Ann"], people["Vic"]
    job = await add_job(services, ann)
    file = await services.files.intake("letter.txt", b"The test was positive.", ann.id)
    async with services.database.session() as session:
        session.add_all([job_file(job.id, file.id), JobGrantRow(job_id=job.id, person_id=vic.id)])
    limits = await services.policy.effective(job.id)
    opened = await services.sources.add_file(job.id, file.id, limits=limits)
    await need_sign_in(services, people["Olga"])
    path = f"/jobs/{job.id}"

    async def seen_by(name: str) -> tuple[int, int]:
        await become(services, client, people[name])
        text = await client.get(f"{path}/sources/{opened.source.id}")
        return text.status_code, len((await client.get(path)).json()["sources"])

    assert await seen_by("Vic") == (200, 1)
    await become(services, client, ann)
    assert (await client.patch(f"{path}/materials/A", json={"removed": True})).is_success
    assert await seen_by("Vic") == (404, 0)
    for name in ("Ann", "Olga"):  # who handed it over, and an owner
        assert await seen_by(name) == (200, 1)


async def test_a_result_from_a_job_that_one_may_not_see_does_not_name_it(
    services, client, people, model
) -> None:
    ann, vic = people["Ann"], people["Vic"]
    first, second = await add_job(services, ann), await add_job(services, ann)
    origin = FileOrigin(
        how="result", job_id=first.id, job_title="Takeover", deliverable_id="dlv_1", version=2
    )
    file = await services.files.intake("summary.txt", b"Seven buses.", ann.id, origin=origin)
    async with services.database.session() as session:
        session.add_all(
            [job_file(second.id, file.id), JobGrantRow(job_id=second.id, person_id=vic.id)]
        )
    await need_sign_in(services, people["Olga"])

    async def told(name: str) -> list[dict]:
        await become(services, client, people[name])
        job = (await client.get(f"/jobs/{second.id}")).json()
        alone = (await client.get(f"/files/{file.id}")).json()
        return [each["origin"] for each in (*job["materials"], *job["files"], alone)]

    whole = origin.model_dump(mode="json")
    assert await told("Ann") == [whole] * 3
    assert (
        await told("Vic") == [whole | {"job_id": None, "job_title": "", "deliverable_id": None}] * 3
    )


async def test_the_letters_of_the_start_sheet_are_those_of_the_job(client, model, upload):
    """A was removed before the start. "Change B" must not change what was C there."""
    names = ("scan.pdf", "ledger.py", "offer.eml")
    _, ledger, offer = [await upload(name, name.encode()) for name in names]
    wanted = {
        "request": "Change B and keep C as background",
        "materials": [{"file_id": ledger, "letter": "B"}, {"file_id": offer, "letter": "C"}],
    }
    job = (await client.post("/jobs", json=wanted)).json()
    listed = [(each["letter"], each["path"]) for each in job["materials"]]
    assert listed == [("B", "ledger.py"), ("C", "offer.eml")]
    path = f"/jobs/{job['id']}/materials"
    [later] = (await client.post(path, json=[{"file_id": await upload("d.txt", b"d")}])).json()
    assert later["letter"] == "D"


@pytest.mark.parametrize("letters", [("B", "B"), ("b", None), ("B2", None), ("ABCD", None)])
async def test_a_letter_that_cannot_be_kept_starts_no_job(client, model, upload, letters):
    files = [await upload(f"{number}.txt", b"%d" % number) for number in (1, 2)]
    pairs = zip(files, letters, strict=True)
    materials = [{"file_id": file, "letter": letter} for file, letter in pairs]
    wanted = {"request": "Change B", "materials": materials}
    assert (await client.post("/jobs", json=wanted)).status_code == 422
    assert (await client.get("/jobs")).json() == []


async def test_a_file_without_a_letter_does_not_take_one_that_is_spoken_for(client, model, upload):
    files = [await upload(f"{number}.txt", b"%d" % number) for number in (1, 2)]
    materials = [{"file_id": files[0]}, {"file_id": files[1], "letter": "A"}]
    job = (await client.post("/jobs", json={"request": "Read A", "materials": materials})).json()
    listed = {each["letter"]: each["path"] for each in job["materials"]}
    assert listed == {"A": "2.txt", "B": "1.txt"}


async def test_a_person_may_show_a_hidden_value_as_they_start(services, client, model, upload):
    files = [
        await upload(name, b"password = 'correct-horse-9f2c'\n") for name in ("a.env", "b.env")
    ]
    materials = [{"file_id": files[0], "show_secrets": True}, {"file_id": files[1]}]
    job = (await client.post("/jobs", json={"request": "Read.", "materials": materials})).json()
    assert [each["show_secrets"] for each in job["materials"]] == [True, False]
    async with services.database.session() as session:
        added = await session.scalar(select(EventRow).where(EventRow.type == "material.added"))
    assert added.data["secrets_shown"] == ["A"]  # who let the models see them is on record


async def test_files_are_named_in_one_way_only(client, model, upload):
    file = await upload("a.txt", b"a")
    both = {"request": "Read.", "file_ids": [file], "materials": [{"file_id": file}]}
    answer = await client.post("/jobs", json=both)
    assert answer.status_code == 422
    assert "not in both" in answer.json()["error"]["message"]


async def test_a_file_comes_with_an_instruction(services, client, people, model, upload):
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    place = {"kind": "element", "words": "The Check button", "selector": "#check"}
    wanted = {
        "kind": "steer",
        "text": "Use this.",
        "materials": [{"file_id": await upload("error.log", b"KeyError"), "use": "facts"}],
        "places": [place],
    }
    command = (await client.post(f"/jobs/{job.id}/commands", json=wanted)).json()
    assert command["materials"] == ["A"]
    assert {**command["places"][0], **place} == command["places"][0]
    [item] = (await client.get(f"/jobs/{job.id}")).json()["materials"]
    assert (item["command_id"], item["use_origin"]) == (command["id"], "chosen")
    pause = await client.post(f"/jobs/{job.id}/commands", json=wanted | {"kind": "pause"})
    assert pause.status_code == 422


async def test_a_place_is_a_few_words(services, client, people):
    """The agent has them in view at every step, and a page can have written them."""
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    for place in ({"kind": "x" * 21}, {"kind": "element", "steps": ["x" * 201]}):
        wanted = {"kind": "steer", "text": "Fix this.", "places": [place]}
        answer = await client.post(f"/jobs/{job.id}/commands", json=wanted)
        assert answer.status_code == 422


async def test_a_revision_brings_files_to_a_job_that_has_ended(
    services, client, people, model, upload
):
    job = await add_job(services, people["Olga"], status=JobStatus.COMPLETE, rules_version=1)
    file = {"file_id": await upload("june.csv", b"a,b")}
    alone = await client.post(f"/jobs/{job.id}/materials", json=[file])
    assert (alone.status_code, alone.json()["error"]["message"]) == (
        409,
        "This job has ended. Add it with a revision.",
    )
    wanted = {"kind": "revise", "text": "With June.", "materials": [file]}
    assert (await client.post(f"/jobs/{job.id}/commands", json=wanted)).status_code == 201
    now = await read_job(services, job.id)
    assert (now.status, now.rules_version) == (JobStatus.QUEUED, RULES_VERSION)
    assert len(await services.materials.of_job(job.id)) == 1


async def test_nothing_of_an_instruction_stays_when_its_file_is_refused(
    services, client, people, model
):
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    wanted = {"kind": "steer", "text": "Use this.", "materials": [{"file_id": "fil_none"}]}
    assert (await client.post(f"/jobs/{job.id}/commands", json=wanted)).status_code == 422
    assert (await client.get(f"/jobs/{job.id}")).json()["commands"] == []


async def test_an_answer_can_be_a_file(services, client, people, model, upload):
    job = await add_job(services, people["Olga"], status=JobStatus.WAITING, waiting_for="question")
    question = point(job.id, job.created_at, text="Which offer?")
    async with services.database.session() as session:
        session.add(question)
    wanted = {"answer": "This one.", "materials": [{"file_id": await upload("offer.txt", b"40")}]}
    path = f"/jobs/{job.id}/questions/{question.id}/answer"
    assert (await client.post(path, json=wanted)).status_code == 200
    assert [each.letter for each in await services.materials.of_job(job.id)] == ["A"]


@pytest.mark.parametrize(
    ("path", "field"), [("commands", "text"), ("questions/x/answer", "answer")]
)
async def test_a_long_text_has_to_be_a_file(services, client, people, path, field):
    job = await add_job(services, people["Olga"])
    answer = await client.post(
        f"/jobs/{job.id}/{path}", json={"kind": "steer", field: "x" * 20_001}
    )
    assert answer.status_code == 422
    problems = answer.json()["error"]["detail"]["problems"]
    assert "This is too long for an instruction. Send it as a file and name it in materials." in [
        each["problem"] for each in problems
    ]
