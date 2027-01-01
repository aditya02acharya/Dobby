"""Reading, editing, previewing and downloading deliverables over HTTP."""

import re

import pytest
from fastapi.routing import APIRoute
from mock_gateway.scenarios.lesson import page

from dobby.api import changes, deliverables, previews, sources
from dobby.contract import ChangedFile, CodeChanges, DeliverableKind, SourceKind
from dobby.core.preview_policy import FRAME
from dobby.store.tables import DeliverableVersionRow, JobGrantRow, SourceRow
from tests.support import documents
from tests.support.company import add_job, become, model, need_sign_in, owner, people
from tests.support.rows import MOMENT, job_file

__all__ = ["model", "owner", "people"]

REPORT = "# Buses\n\nOnly 104 buses run.\n\n![Map](map.png)\n"
SITE = b"<!doctype html><title>Site</title><h1>Hello</h1><script>1</script>"
SEES, CHANGES = {"Olga", "Ann", "Pat", "Vic"}, {"Olga", "Ann"}
PART = "/jobs/{job_id}/deliverables/{report}"
COPY = "/jobs/{job_id}/deliverables/{copy}/versions/1"
EDIT = {"text": "# Buses\n\nOnly 104 buses drive.\n\n", "base_version": 1}

ROUTES = [
    ("GET", "/jobs/{job_id}/sources/{source_id}", None, SEES),
    ("GET", f"{PART}/versions/1", None, SEES),
    ("GET", f"{PART}/versions/1/diff?before=1", None, SEES),
    ("GET", f"{PART}/versions/1/pages/1", None, SEES),
    ("GET", f"{PART}/versions/1/pictures/map.png", None, SEES),
    ("GET", f"{PART}/versions/1/download?format=md", None, SEES),
    ("GET", "/jobs/{job_id}/deliverables/{site}/versions/1/site/index.html", None, SEES),
    ("GET", "/jobs/{job_id}/deliverables/{site}/versions/1/links", None, SEES),
    ("GET", "/jobs/{job_id}/deliverables/{lesson}/versions/1/content-block", None, SEES),
    ("GET", f"{COPY}/changes", None, SEES),
    ("GET", f"{COPY}/changes.patch", None, SEES),
    ("GET", f"{COPY}/files", None, SEES),
    ("GET", f"{COPY}/files/rates.py", None, SEES),
    ("POST", f"{PART}/versions", EDIT, CHANGES),
    ("POST", f"{PART}/locks", {"text": "Buses"}, CHANGES),
    ("DELETE", f"{PART}/locks/{{lock}}", None, CHANGES),
]


@pytest.fixture
async def ids(services, people) -> dict[str, str]:
    """Ann's job, with Pat as its approver and Vic as its viewer. Pia and Max are strangers."""
    job = await add_job(services, people["Ann"])
    text_sha = await services.blobs.put_text("Only 104 of the 120 buses run.")
    source = SourceRow(
        job_id=job.id,
        number=1,
        kind=SourceKind.WEB,
        title="Audit",
        retrieved_at=MOMENT,
        sha256=text_sha,
        text_sha256=text_sha,
    )
    async with services.database.session() as session:
        session.add_all(
            [
                source,
                *(
                    JobGrantRow(job_id=job.id, person_id=people[n].id, can_approve=n == "Pat")
                    for n in ("Pat", "Vic")
                ),
            ]
        )
    make = services.deliverables
    report = await make.create(job.id, DeliverableKind.DOCUMENT, "Bus report", "Bericht für Ann.md")
    site = await make.create(job.id, DeliverableKind.SOFTWARE, "Site", "site.html")
    await make.write(job.id, report.id, REPORT.replace("![Map](map.png)\n", "").encode())
    await make.write(job.id, site.id, SITE)
    lesson = await make.create(job.id, DeliverableKind.INTERACTIVE, "Lesson", "lesson.html")
    await make.write(job.id, lesson.id, page().encode())
    copy = await _changed_copy(services, job.id)
    picture = await services.blobs.put(b"\x89PNG picture")
    async with services.database.session() as session:
        version = await session.get_one(DeliverableVersionRow, (report.id, 1))
        version.pages, version.picture_names, version.pictures = [picture], ["map.png"], [picture]
    await need_sign_in(services, people["Olga"])
    return {"job_id": job.id, "report": report.id, "site": site.id, "source_id": source.id} | {
        "copy": copy,
        "lesson": lesson.id,
    }


async def _changed_copy(services, job_id: str) -> str:
    """Of a program that the person gave, compared by the worker."""
    given = await services.files.intake("rates.py", b"x = 1\n")
    async with services.database.session() as session:
        session.add(job_file(job_id, given.id, "rates.py"))
        await session.flush()
        row = await services.deliverables.add(
            session, job_id, DeliverableKind.SOFTWARE, "Rates", "rates.py", base_file_id=given.id
        )
    await services.deliverables.write(job_id, row.id, b"x = 2\n")
    await _compared(services, row.id, 1)
    return row.id


async def _compared(services, copy: str, number: int) -> None:
    changes = CodeChanges(
        against="rates.py",
        files=[ChangedFile(path="rates.py", status="changed", added=1, removed=1)],
    )
    async with services.database.session() as session:
        version = await session.get_one(DeliverableVersionRow, (copy, number))
        version.changes_at = MOMENT
        version.patch_sha256 = await services.blobs.put(b"diff --git a/rates.py b/rates.py\n")
        version.changes_sha256 = await services.blobs.put_text(changes.model_dump_json())


@pytest.mark.parametrize("name", ["Olga", "Ann", "Pat", "Vic", "Pia", "Max"])
async def test_each_person_gets_through_exactly_the_right_doors(
    services, client, people, ids, name
):
    await become(services, client, people[name])
    lock = "lck_none"
    for method, path, body, allowed in ROUTES:
        answer = await client.request(method, path.format(**ids, lock=lock), json=body)
        if name in allowed:
            assert answer.status_code < 400, (method, path, answer.text)
        else:
            assert answer.status_code in {403, 404}, (method, path, answer.text)
        if method == "POST" and name in allowed:
            lock = answer.json()["locked"][0]["id"]


@pytest.mark.parametrize(("method", "path", "body"), [route[:3] for route in ROUTES])
async def test_nobody_gets_in_without_signing_in(client, ids, method, path, body):
    answer = await client.request(method, path.format(**ids, lock="x"), json=body)
    assert answer.status_code == 401


def test_no_route_is_missing_here():
    tried = {(method, path.partition("?")[0]) for method, path, *_ in ROUTES}
    generic = {
        (method, re.sub(r"/versions/1", "/versions/{version}", path)
            .replace("{report}", "{deliverable_id}").replace("{site}", "{deliverable_id}")
            .replace("{copy}", "{deliverable_id}")
            .replace("{lesson}", "{deliverable_id}").replace("rates.py", "{path:path}")
            .replace("pages/1", "pages/{page}").replace("map.png", "{name:path}")
            .replace("index.html", "{path:path}").replace("{lock}", "{lock_id}"))
        for method, path in tried
    }  # fmt: skip
    offered = {
        (method, route.path)
        for module in (changes, deliverables, previews, sources)
        for route in module.router.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    }
    token = "/versions/{version}/site/~{token}/{path:path}"  # its token is the permission
    assert offered - generic == {("GET", deliverables.router.prefix + token)}


@pytest.fixture
async def ann(services, client, people, ids):
    await become(services, client, people["Ann"])
    return client


def _path(ids: dict[str, str], rest: str, name: str = "report") -> str:
    return f"/jobs/{ids['job_id']}/deliverables/{ids[name]}{rest}"


async def test_a_source_is_read_as_it_was_opened(ann, ids):
    answer = await ann.get(f"/jobs/{ids['job_id']}/sources/{ids['source_id']}")

    assert answer.json()["text"] == "Only 104 of the 120 buses run."
    assert answer.json()["source"]["title"] == "Audit"
    assert (await ann.get(f"/jobs/{ids['job_id']}/sources/src_other")).status_code == 404


async def test_an_edit_locks_what_changed_and_shows_in_the_difference(ann, ids):
    edited = await ann.post(_path(ids, "/versions"), json=EDIT)
    diff = await ann.get(_path(ids, "/versions/2/diff"), params={"before": 1})

    assert edited.status_code == 201
    assert [each["text"] for each in edited.json()["locked"]] == ["Only 104 buses drive."]
    changed = [each for each in diff.json()["parts"] if each["kind"] != "same"]
    assert [(each["before"], each["after"]) for each in changed] == [("run", "drive")]


async def test_a_download_can_be_kept_and_continued(ann, ids):
    path = _path(ids, "/versions/1/download?format=md")

    whole = await ann.get(path)
    known = await ann.get(path, headers={"If-None-Match": whole.headers["etag"]})
    rest = await ann.get(path, headers={"Range": "bytes=10-", "If-Range": whole.headers["etag"]})
    stale = await ann.get(path, headers={"Range": "bytes=10-", "If-Range": '"other"'})

    assert whole.headers["content-disposition"].startswith("attachment; filename*=utf-8''Bericht")
    assert whole.headers["x-content-type-options"] == "nosniff"
    assert (known.status_code, known.content) == (304, b"")
    assert (rest.status_code, rest.content) == (206, whole.content[10:])
    assert (stale.status_code, stale.content) == (200, whole.content)


async def test_a_pdf_that_is_not_ready_says_when_to_come_back(ann, ids):
    answer = await ann.get(_path(ids, "/versions/1/download?format=pdf"))

    error = answer.json()["error"]
    assert (answer.status_code, error["code"]) == (409, "not_ready")
    assert "Try again in a minute" in error["message"]


async def test_what_was_changed_is_read_once_it_was_compared(ann, services, ids):
    answer = await ann.get(COPY.format(**ids) + "/changes")
    assert (answer.json()["against"], answer.json()["files"][0]["path"]) == ("rates.py", "rates.py")
    patch = await ann.get(COPY.format(**ids) + "/changes.patch")
    assert patch.headers["content-disposition"] == 'attachment; filename="changes.patch"'
    assert patch.content.startswith(b"diff --git ")

    await services.deliverables.write(ids["job_id"], ids["copy"], b"x = 3\n")
    second = COPY.format(**ids).replace("versions/1", "versions/2")
    for part in ("changes", "changes.patch"):
        waiting = await ann.get(f"{second}/{part}")
        assert (waiting.status_code, waiting.json()["error"]["code"]) == (409, "not_ready")
    file = await ann.get(f"{second}/files/rates.py")
    assert file.json() == {"path": "rates.py", "text": "x = 3\n", "size_bytes": 6}
    assert (await ann.get(f"{second}/files/../secret")).status_code == 404
    assert (await ann.get(_path(ids, "/versions/1/changes"))).status_code == 404


async def test_a_page_that_does_not_exist(ann, ids):
    assert (await ann.get(_path(ids, "/versions/1/pages/0"))).status_code == 404
    assert (await ann.get(_path(ids, "/versions/1/pages/2"))).status_code == 404


async def test_a_site_opens_without_a_cookie_and_without_any_rights(ann, ids, clock):
    first = await ann.get(_path(ids, "/versions/1/site/index.html", "site"))
    address = first.headers["location"].removeprefix("/api")
    del ann.headers["Cookie"]  # as in a sandboxed frame

    page = await ann.get(address)

    policy = dict(
        part.partition(" ")[::2] for part in page.headers["content-security-policy"].split("; ")
    )
    assert first.status_code == 307
    assert "<h1>Hello</h1>" in page.text
    assert policy["sandbox"] == FRAME  # above all not allow-same-origin
    assert policy["default-src"] == policy["form-action"] == policy["base-uri"] == "'none'"
    assert policy["frame-ancestors"] == "'self'"
    folder = "localhost/api" + address.rpartition("/")[0] + "/"
    assert policy["connect-src"] == folder
    assert page.headers["connection-allowlist"] == "(response-origin)", "or WebRTC gets out"
    assert (await ann.get(address.replace("index.html", "nothing.js"))).status_code == 404


async def test_a_site_address_is_good_for_one_version_and_a_while(ann, ids, clock):
    first = await ann.get(_path(ids, "/versions/1/site/", "site"))
    address = first.headers["location"].removeprefix("/api")
    del ann.headers["Cookie"]

    other = await ann.get(address.replace(ids["site"], ids["report"]))
    forged = await ann.get(re.sub(r"~\d+", "~9999999999", address))
    clock.advance(5 * 3600)
    late = await ann.get(address)

    assert {other.status_code, forged.status_code, late.status_code} == {403}


async def test_a_text_is_no_website(ann, ids):
    assert (await ann.get(_path(ids, "/versions/1/site/index.html"))).status_code == 404


async def test_the_links_of_a_site_are_those_of_all_its_pages(ann, ids, services):
    make = services.deliverables
    pages = {
        "index.html": '<a href="https://a.example/x?b=1&amp;c=2">A</a><a href="more.html">More</a>',
        "more.html": '<a href="tel:+44 1">Call</a><a href="https://a.example/x?b=1&amp;c=2">A</a>',
        "links.js": 'at = `<a href="https://script.example">`',
    }
    zipped = await make.create(ids["job_id"], DeliverableKind.DESIGN, "Pages", "pages.zip")
    await make.write(ids["job_id"], zipped.id, documents.zipped(pages))
    found = await ann.get(_path(ids | {"zipped": zipped.id}, "/versions/1/links", "zipped"))
    assert found.json() == ["https://a.example/x?b=1&c=2", "tel:+44 1"]
    assert (await ann.get(_path(ids, "/versions/1/links"))).status_code == 404, "a text has none"


async def test_the_questions_of_a_page_are_a_list_too(ann, ids):
    questions = await ann.get(_path(ids, "/versions/1/content-block", "lesson"))
    assert questions.json()["items"][1]["answer"] == ["$30"]
    assert questions.json()["for"] == "Children of ten to twelve"
    none = await ann.get(_path(ids, "/versions/1/content-block", "site"))
    assert (none.status_code, none.json()["error"]["message"]) == (
        404, "This page has no list of its questions."
    )  # fmt: skip


async def test_a_page_is_prepared_in_the_frame_only(ann, ids):
    framed = await ann.get(
        _path(ids, "/versions/1/site/index.html", "lesson"), follow_redirects=True
    )
    assert framed.text.startswith("<!doctype html><script>")
    assert "allow-modals" in framed.headers["content-security-policy"]
    file = await ann.get(_path(ids, "/versions/1/download?format=html", "lesson"))
    assert "dobby-pins" in framed.text
    assert "dobby-pins" not in file.text
