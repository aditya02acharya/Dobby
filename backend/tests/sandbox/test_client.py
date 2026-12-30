"""How the client reads the service's answers, with the service played by the test."""

from collections.abc import Callable

import httpx2
import pytest

from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import (
    CouldNotProcess,
    SandboxFileMissing,
    SandboxRefused,
    SandboxTooLarge,
    SandboxUnavailable,
)
from dobby.sandbox.models import ChangedFile
from dobby.sandbox.noise import without_noise


def sandbox(answer: Callable[[httpx2.Request], httpx2.Response], token: str = "t") -> Sandbox:
    return Sandbox("http://sandbox:8070", lambda: token, httpx2.MockTransport(answer))


def refusal(status: int, code: str = "x", **detail) -> httpx2.Response:
    error = {"code": code, "message": f"Because of {code}.", "detail": detail}
    return httpx2.Response(status, json={"error": error})


async def test_a_token_that_the_service_renewed_is_read_again():
    tokens = iter(["old", "new"])
    accepted = {"old"}
    seen = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        token = request.headers["authorization"].removeprefix("Bearer ")
        seen.append((token, request.content))
        return httpx2.Response(
            200 if token in accepted else 401, json={"path": "a", "size": 1, "sha256": ""}
        )

    client = Sandbox("http://sandbox", lambda: next(tokens), httpx2.MockTransport(answer))
    await client.put("job", "a", b"1")
    accepted.clear()
    accepted.add("new")
    await client.put("job", "a", b"2")
    assert seen == [("old", b"1"), ("old", b"2"), ("new", b"2")]


async def test_a_file_from_the_disk_is_sent_again_from_its_beginning(tmp_path):
    (tmp_path / "a").write_bytes(b"content")
    tokens, seen = iter(["old", "old", "new"]), []

    async def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append((await request.aread(), request.headers["content-length"]))
        accepted = request.headers["authorization"] == "Bearer new" or len(seen) == 1
        return httpx2.Response(
            200 if accepted else 401, json={"path": "a", "size": 7, "sha256": ""}
        )

    client = Sandbox("http://sandbox", lambda: next(tokens), httpx2.MockTransport(answer))
    next(tokens)
    await client.put("job", "a", b"content")
    await client.put("job", "a", tmp_path / "a")
    assert seen == [(b"content", "7")] * 3


async def test_the_service_says_how_large_a_file_may_be(monkeypatch):
    monkeypatch.setattr("dobby.sandbox.client.LARGEST_UPLOAD", 10)
    largest = 10
    sent = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/health":
            return httpx2.Response(200, json={"status": "ok", "max_file_bytes": largest})
        sent.append(request.content)
        return httpx2.Response(200, json={"path": "a", "size": 1, "sha256": "", "files": 1})

    client = sandbox(answer)
    with pytest.raises(SandboxTooLarge):
        await client.put("job", "a", bytes(11))
    largest = 11  # somebody has raised the setting
    await client.put("job", "a", bytes(11))
    await client.put_archive("job", "a", bytes(11))
    with pytest.raises(SandboxTooLarge):
        await client.put_archive("job", "a", bytes(12))
    assert sent == [bytes(11)] * 2


async def test_a_wrong_token_is_explained_and_not_tried_for_ever():
    requests = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return refusal(401)

    with pytest.raises(SandboxUnavailable, match="same token file"):
        await sandbox(answer).list("job")
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("status", "code", "error"),
    [
        (404, "not_found", SandboxFileMissing),
        (413, "too_large", SandboxTooLarge),
        (400, "bad_path", SandboxRefused),
        (422, "could_not_process", CouldNotProcess),
        (503, "busy", SandboxUnavailable),
    ],
)
async def test_what_the_caller_did_wrong_differs_from_what_the_service_did(status, code, error):
    with pytest.raises(error, match=f"Because of {code}") as raised:
        await sandbox(lambda _: refusal(status, code, log="why")).get("job", "a")
    assert type(raised.value) is error


async def test_a_service_that_is_down_or_makes_no_sense_is_unavailable():
    def down(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    for answer in (down, lambda _: httpx2.Response(200, text="<html>")):
        with pytest.raises(SandboxUnavailable):
            await sandbox(answer).list("job")
    status = await sandbox(down).status()
    assert (status.ok, status.isolation) == (False, "unknown")
    assert "could not be reached" in status.detail


async def test_a_download_stops_at_its_limit():
    client = sandbox(lambda _: httpx2.Response(200, content=b"x" * 3_000_000))
    with pytest.raises(SandboxTooLarge, match="larger than 2 MB"):
        await client.get("job", "big.bin", max_bytes=2 * 1024 * 1024)
    assert len(await client.get("job", "big.bin", max_bytes=3_000_000)) == 3_000_000


def test_caches_are_not_reported_as_work():
    noise = [
        "a/__pycache__/x.cpython-314.pyc", ".cache/fontconfig/x", "node_modules/a/b.js",
        ".~lock.plan.xlsx#", "x.tmp",
    ]  # fmt: skip
    work = ["report.docx", "src/cache.py", "data/.env.example"]
    files = [ChangedFile(path=path, change="created") for path in [*noise, *work]]
    assert [file.path for file in without_noise(files)] == work


@pytest.mark.parametrize(
    "path", ["../../job_b/files/a", "a/../../../job_b/files/a", "..", ".", "", "a" * 5000]
)
async def test_a_path_cannot_lead_into_the_files_of_another_job(path):
    """The HTTP client resolves `..` before the service could see and refuse it."""
    asked = []
    client = sandbox(lambda request: asked.append(request) or httpx2.Response(200))
    for attempt in (client.get("job_a", path), client.put("job_a", path, b""),
                    client.delete("job_a", path)):  # fmt: skip
        with pytest.raises(SandboxRefused):
            await attempt
    assert asked == []


async def test_odd_names_are_sent_whole():
    asked = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request.url.raw_path)
        return httpx2.Response(200)

    for path in ("a..b/100%.txt", "a?b#c", "%2e%2e/x", "\ud800"):
        await sandbox(answer).get("job", path)
    assert asked == [
        b"/jobs/job/files/a..b/100%25.txt",
        b"/jobs/job/files/a%3Fb%23c",
        b"/jobs/job/files/%252e%252e/x",
        b"/jobs/job/files/%3F",
    ]


async def test_a_token_file_that_cannot_be_read_is_an_answer():
    def forbidden() -> str:
        raise PermissionError

    client = Sandbox("http://sandbox", forbidden, httpx2.MockTransport(lambda _: refusal(401)))
    status = await client.status()
    assert (status.ok, "permissions" in status.detail) == (False, True)
