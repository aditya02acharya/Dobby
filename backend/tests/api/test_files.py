import httpx2
import pytest

from dobby.contract import PersonWrite, Role
from dobby.store.tables import JobFileRow, PersonRow
from tests.support.rows import MOMENT, job_row
from tests.support.sign_in import use_session


async def upload(client, name: str = "notes.html", data: bytes = b"<script>hi</script>"):
    return await client.post("/files", files={"file": (name, data)})


async def test_a_file_comes_back_unchanged_and_never_runs_in_our_page(client):
    created = await upload(client)
    assert created.status_code == 201
    info = created.json()
    assert (info["name"], info["size_bytes"], info["private"]) == ("notes.html", 19, True)
    assert (await client.get(f"/files/{info['id']}")).json() == info

    content = await client.get(f"/files/{info['id']}/content")
    assert content.content == b"<script>hi</script>"
    assert content.headers["content-disposition"].startswith("attachment")
    assert content.headers["x-content-type-options"] == "nosniff"
    assert content.headers["content-security-policy"] == "sandbox"


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\ann\\plan.docx", "plan.docx"),
        ("a\r\nb.txt", "ab.txt"),
        ("/", "file"),
        ("a/..", "file"),
        (".env", ".env"),
        ("x" * 300 + ".pdf", "x" * 196 + ".pdf"),
        ("報" * 100 + ".docx", "報" * 65 + ".docx"),
    ],
)
async def test_only_a_plain_file_name_is_kept(services, given, kept):
    assert (await services.files.intake(given, b"x")).name == kept


@pytest.mark.parametrize(
    ("name", "media_type"),
    [
        ("offer.pdf", "application/pdf"),
        ("logs.tar.gz", "application/gzip"),
        ("data:text/html,offer.pdf", "application/pdf"),  # a file name and not a URL
        ("unknown.zzz", "application/octet-stream"),
    ],
)
async def test_the_media_type_comes_from_the_name(services, name, media_type):
    assert (await services.files.intake(name, b"x")).media_type == media_type


async def test_contents_that_are_gone_are_reported_as_missing(client, services):
    file = (await upload(client)).json()
    services.blobs.path(file["sha256"]).unlink()
    response = await client.get(f"/files/{file['id']}/content")
    assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found")


async def test_empty_and_oversized_files_are_refused(client, services):
    empty = await upload(client, "empty.txt", b"")
    assert (empty.status_code, empty.json()["error"]["code"]) == (422, "invalid")
    large = await upload(client, "large.bin", b"x" * 1024 * 1024)
    assert (large.status_code, large.json()["error"]["code"]) == (413, "too_large")


async def test_a_body_without_a_declared_size_is_measured_as_it_arrives(server_url):
    async def body():
        for _ in range(40):
            yield b" " * 65536

    async with httpx2.AsyncClient() as client:
        response = await client.post(
            f"{server_url}/session", content=body(), headers={"Content-Type": "application/json"}
        )
    assert (response.status_code, response.json()["error"]["code"]) == (413, "too_large")


async def test_a_file_is_visible_to_its_uploader_and_to_people_on_the_job(client, services):
    file = (await upload(client)).json()
    [owner] = await services.people.everyone()
    await services.people.change(owner.id, _with_passcode("Owner", Role.OWNER), owner)
    ben = await services.people.add(_with_passcode("Ben", Role.MEMBER), owner)
    use_session(client, await services.sessions.start(ben.id))
    assert (await client.get(f"/files/{file['id']}/content")).status_code == 404

    async with services.database.session() as session:
        job = job_row(requested_by="Ben", requested_by_id=ben.id)
        session.add(job)
        session.add(JobFileRow(job_id=job.id, file_id=file["id"]))
    assert (await client.get(f"/files/{file['id']}/content")).status_code == 200


async def test_a_viewer_cannot_upload(client, services):
    [owner] = await services.people.everyone()
    await services.people.change(owner.id, _with_passcode("Owner", Role.OWNER), owner)
    async with services.database.session() as session:
        viewer = PersonRow(name="Vi", role=Role.VIEWER, created_at=MOMENT)
        session.add(viewer)
    use_session(client, await services.sessions.start(viewer.id))
    assert (await upload(client)).status_code == 403


def _with_passcode(name: str, role: Role) -> PersonWrite:
    return PersonWrite(name=name, role=role, passcode="correct horse")
