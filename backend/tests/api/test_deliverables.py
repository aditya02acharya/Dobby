"""Reading, editing, previewing and downloading deliverables over HTTP."""

import re

import pytest
from fastapi.routing import APIRoute

from dobby.api import deliverables, previews, sources
from dobby.contract import DeliverableKind, SourceKind
from dobby.store.tables import DeliverableVersionRow, JobGrantRow, SourceRow
from tests.support.company import add_job, become, model, need_sign_in, owner, people
from tests.support.rows import MOMENT

__all__ = ["model", "owner", "people"]

REPORT = "# Buses\n\nOnly 104 buses run.\n\n![Map](map.png)\n"
SITE = b"<!doctype html><title>Site</title><h1>Hello</h1><script>1</script>"
SEES, CHANGES = {"Olga", "Ann", "Pat", "Vic"}, {"Olga", "Ann"}
PART = "/jobs/{job_id}/deliverables/{report}"
EDIT = {"text": "# Buses\n\nOnly 104 buses drive.\n\n", "base_version": 1}

ROUTES = [
    ("GET", "/jobs/{job_id}/sources/{source_id}", None, SEES),
    ("GET", f"{PART}/versions/1", None, SEES),
    ("GET", f"{PART}/versions/1/diff?before=1", None, SEES),
    ("GET", f"{PART}/versions/1/pages/1", None, SEES),
    ("GET", f"{PART}/versions/1/pictures/map.png", None, SEES),
    ("GET", f"{PART}/versions/1/download?format=md", None, SEES),
    ("GET", "/jobs/{job_id}/deliverables/{site}/versions/1/site/index.html", None, SEES),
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
    picture = await services.blobs.put(b"\x89PNG picture")
    async with services.database.session() as session:
        version = await session.get_one(DeliverableVersionRow, (report.id, 1))
        version.pages, version.picture_names, version.pictures = [picture], ["map.png"], [picture]
    await need_sign_in(services, people["Olga"])
    return {"job_id": job.id, "report": report.id, "site": site.id, "source_id": source.id}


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
            .replace("pages/1", "pages/{page}").replace("map.png", "{name:path}")
            .replace("index.html", "{path:path}").replace("{lock}", "{lock_id}"))
        for method, path in tried
    }  # fmt: skip
    offered = {
        (method, route.path)
        for module in (deliverables, previews, sources)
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
    assert policy["sandbox"] == "allow-scripts"  # above all not allow-same-origin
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
