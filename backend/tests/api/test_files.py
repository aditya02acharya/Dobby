import asyncio

import httpx2
import pytest
from fastapi import FastAPI

from dobby.api.body_limit import BodyLimit
from dobby.contract import DeliverableKind, JobStatus, PersonWrite, Role
from dobby.store.tables import FileRow, PersonRow
from tests.support.rows import MOMENT, job_file, job_row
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


async def test_a_file_is_sent_as_it_is(client, services):
    code = b"\tif x:\r\n" * 3_000 + b"   "  # without a line break at the end
    query = {"name": "../Größe & co.py", "how": "pasted"}
    created = await client.put("/files", params=query, content=code)
    assert created.status_code == 201
    info = created.json()
    assert (info["name"], info["origin"]["how"]) == ("Größe & co.py", "pasted")
    assert info["receipt"]["what"] == "3,001 lines of Python"
    assert (await client.get(f"/files/{info['id']}/content")).content == code
    assert (await client.put("/files", params={"name": "a", "how": "stolen"})).status_code == 422
    assert (await client.put("/files", content=b"a")).status_code == 422


async def test_empty_and_oversized_files_are_refused(client, services):
    for send in (put, upload):
        empty = await send(client, "empty.txt", b"")
        assert (empty.status_code, empty.json()["error"]["code"]) == (422, "invalid")
        large = await send(client, "large.bin", b"x" * (1024 * 1024 + 1))
        assert (large.status_code, large.json()["error"]["code"]) == (413, "too_large")
        assert "larger than 1 MB, the most " in large.json()["error"]["message"]


async def put(client, name: str, data: bytes):
    return await client.put("/files", params={"name": name}, content=data)


def test_only_files_may_be_large():
    limit = BodyLimit(FastAPI(), max_mb=250)
    routes = [
        ("PUT", "/api/files"),
        ("POST", "/api/files"),
        ("PUT", "/api/files/x"),
        ("POST", "/api/jobs"),
    ]
    assert [limit.most({"method": how, "path": path}) for how, path in routes] == [250, 50, 2, 2]


async def test_a_file_that_stops_half_way_leaves_nothing_behind(server_url, services, caplog):
    async def half():
        yield b"x" * 100_000
        raise ConnectionError("The person closed the page.")

    async with httpx2.AsyncClient() as client:
        with pytest.raises(ConnectionError):
            await client.put(f"{server_url}/files", params={"name": "a.txt"}, content=half())
    folder = services.settings.blob_dir
    for _ in range(100):
        left = [
            path for path in folder.rglob("*") if path.is_file() and path.name != "installation"
        ]
        if not left:
            break
        await asyncio.sleep(0.05)
    assert left == []
    await asyncio.sleep(0.2)
    assert not [each for each in caplog.records if each.levelname == "ERROR"]


async def test_a_mail_brings_its_attachments(client):
    mail = b"From: a@a.example\nSubject: Plan\nMIME-Version: 1.0\n"
    mail += b"Content-Type: multipart/mixed; boundary=X\n\n--X\n\nSee this\n--X\n"
    mail += b"Content-Disposition: attachment; filename=plan.csv\n\na,1\n--X--\n"
    info = (await put(client, "mail.eml", mail)).json()
    [attached] = info["with_it"]
    assert (attached["name"], attached["receipt"]["what"]) == ("plan.csv", "1 row, 2 columns")
    assert (await client.get(f"/files/{attached['id']}")).json()["with_it"] == []


async def test_the_beginning_of_a_file_is_only_for_those_who_may_open_it(client, services):
    file = (await put(client, "plan.md", b"# Plan\nBuy buses")).json()
    peek = await client.get(f"/files/{file['id']}/peek")
    assert (peek.json()["kind"], peek.json()["text"]) == ("text", "# Plan\nBuy buses")
    [owner] = await services.people.everyone()
    await services.people.change(owner.id, _with_passcode("Owner", Role.OWNER), owner)
    ben = await services.people.add(_with_passcode("Ben", Role.MEMBER), owner)
    use_session(client, await services.sessions.start(ben.id))
    assert (await client.get(f"/files/{file['id']}/peek")).status_code == 404


async def test_a_result_is_handed_over_to_a_new_job(client, services):
    """It takes along how far it can be trusted."""
    [owner] = await services.people.everyone()
    async with services.database.session() as session:
        job = job_row(
            title="A lesson",
            status=JobStatus.PARTIAL,
            requested_by_id=owner.id,
            read_private=True,
            read_untrusted=False,
        )
        session.add(job)
    page = await services.deliverables.create(
        job.id, DeliverableKind.INTERACTIVE, "Swing", "swing.html"
    )
    await services.deliverables.write(job.id, page.id, b"<!doctype html><p>The swing</p>")
    wanted = {"job_id": job.id, "deliverable_id": page.id, "version": 1}
    created = await client.post("/files/from-result", json=wanted)
    assert created.status_code == 201, created.text
    info = created.json()
    assert info["origin"] == {"how": "result", "job_title": "A lesson", "partial": True, **wanted}
    assert info["name"].startswith("swing")
    assert info["name"].endswith(".html")
    assert "The swing" in (await client.get(f"/files/{info['id']}/content")).text
    async with services.database.session() as session:
        row = await session.get_one(FileRow, info["id"])
        assert (row.private, row.untrusted) == (True, False)

    await services.people.change(owner.id, _with_passcode("Owner", Role.OWNER), owner)
    ben = await services.people.add(_with_passcode("Ben", Role.MEMBER), owner)
    use_session(client, await services.sessions.start(ben.id))
    assert (await client.post("/files/from-result", json=wanted)).status_code == 404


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
        session.add(job_file(job.id, file["id"]))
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
