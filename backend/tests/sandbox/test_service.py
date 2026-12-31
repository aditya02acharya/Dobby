"""The client against the real image."""

import asyncio
from collections.abc import AsyncGenerator

import pytest

from dobby.core.canonical import sha256
from dobby.sandbox.browser_models import BrowseRequest, Step, Viewport
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import (
    CouldNotProcess,
    SandboxFileMissing,
    SandboxRefused,
    SandboxTooLarge,
    SandboxUnavailable,
)
from tests.support import documents
from tests.support.sandbox import running_sandbox

JOB = "job_client"


@pytest.fixture
async def sandbox(sandbox_server: tuple[str, str]) -> AsyncGenerator[Sandbox]:
    url, token = sandbox_server
    client = Sandbox(url, lambda: token)
    await client.status()
    yield client
    await client.clear(JOB)
    await client.close()


async def test_files_are_kept_as_they_are(sandbox):
    stored = await sandbox.put(JOB, "in/Größe & more #1.txt", b"\x00\xffdata")
    assert (stored.path, stored.size) == ("in/Größe & more #1.txt", 6)
    assert await sandbox.get(JOB, stored.path) == b"\x00\xffdata"
    assert (await sandbox.list(JOB)).files == [stored]
    with pytest.raises(SandboxTooLarge):
        await sandbox.get(JOB, stored.path, max_bytes=5)

    await sandbox.delete(JOB, stored.path)
    await sandbox.delete(JOB, stored.path)  # harmless
    with pytest.raises(SandboxFileMissing):
        await sandbox.get(JOB, stored.path)
    with pytest.raises(SandboxRefused):
        await sandbox.put(JOB, "../outside", b"x")


async def test_a_file_is_sent_from_the_disk(sandbox, tmp_path):
    (tmp_path / "large").write_bytes(b"0123456789" * 300_000)
    stored = await sandbox.put(JOB, "large", tmp_path / "large")
    assert (stored.size, stored.sha256) == (3_000_000, sha256(b"0123456789" * 300_000))


async def test_a_project_goes_there_in_one_piece(sandbox):
    await sandbox.put(JOB, "work/B/old.py", b"")
    await sandbox.put(JOB, "work/C/other.py", b"")
    assert await sandbox.put_archive(JOB, "work/B", documents.zipped({"a/é.py": b"\r\n"})) == 1
    paths = [file.path for file in (await sandbox.list(JOB)).files]
    assert paths == ["work/B/a/é.py", "work/C/other.py"]
    for bad in (documents.zipped({"../x": b""}), b"no zip"):
        with pytest.raises(SandboxRefused):
            await sandbox.put_archive(JOB, "work/B", bad)
    assert await sandbox.get(JOB, "work/B/a/é.py") == b"\r\n"
    with pytest.raises(SandboxRefused):
        await sandbox.put_archive(JOB, "../other", documents.zipped({}))


async def test_one_job_does_not_reach_the_files_of_another(sandbox):
    await sandbox.put("job_other", "salaries.csv", b"secret")
    for path in ("../../job_other/files/salaries.csv", "../job_other/salaries.csv",
                 "/workspaces/job_other/salaries.csv"):  # fmt: skip
        with pytest.raises(SandboxRefused):
            await sandbox.get(JOB, path)
    await sandbox.clear("job_other")


async def test_a_program_reports_its_result_and_its_files(sandbox):
    code = "import sys; open('out.csv', 'w').write(sys.stdin.read()); import helper"
    await sandbox.put(JOB, "helper.py", b"print('hi')")
    done = await sandbox.exec(JOB, ["python3", "-c", code], stdin="a,b", env={"LANG": "C"})
    assert done.ok, done.stderr
    assert done.stdout == "hi\n"
    assert [(f.path, f.change) for f in done.changed_files] == [("out.csv", "created")]

    failed = await sandbox.exec(JOB, shell="echo no >&2; mkdir -p .cache; touch .cache/x; exit 3")
    assert (failed.ok, failed.exit_code, failed.stderr) == (False, 3, "no\n")
    assert (failed.changed_files, failed.hidden_changes) == ([], 1)

    slow = await sandbox.exec(JOB, ["sleep", "30"], timeout=1)
    assert (slow.ok, slow.timed_out) == (False, True)


async def test_cancelling_the_call_ends_the_program(sandbox):
    running = asyncio.create_task(
        sandbox.exec(JOB, shell="for i in $(seq 100); do date +%s%N > beat; sleep 0.1; done")
    )
    async with asyncio.timeout(20):
        while not (await sandbox.list(JOB)).files:
            await asyncio.sleep(0.1)
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    async with asyncio.timeout(20):
        while (await sandbox.health()).running:
            await asyncio.sleep(0.1)
    last = await sandbox.get(JOB, "beat")
    await asyncio.sleep(0.5)
    assert await sandbox.get(JOB, "beat") == last


async def test_a_document_becomes_pages(sandbox):
    await sandbox.put(JOB, "offer.docx", documents.word())
    rendered = await sandbox.render(JOB, "offer.docx", dpi=60)
    assert rendered.page_count == len(rendered.pages) == 1
    [page] = rendered.pages
    image = await sandbox.result(JOB, rendered.result_id, page.name)
    assert image.startswith(b"\x89PNG")
    assert len(image) == page.size
    await sandbox.put(JOB, "broken.docx", b"not a document")
    with pytest.raises(CouldNotProcess):
        await sandbox.render(JOB, "broken.docx")


async def test_a_workbook_is_recalculated(sandbox):
    await sandbox.put(JOB, "costs.xlsx", documents.workbook())
    result = await sandbox.recalculate(JOB, "costs.xlsx", {"Costs!B2": 21})
    [formula] = result.formulas
    assert (formula.cell, formula.after, formula.depends_on_set) == ("Costs!B5", 42, True)
    assert result.error_count == 0


async def test_a_page_is_used_like_a_person_would(sandbox):
    page = (
        b"<html lang=en><title>Tool</title><button onclick=\"this.textContent='Done'\">Go</button>"
    )
    await sandbox.put(JOB, "index.html", page)
    seen = await sandbox.browse(
        JOB,
        BrowseRequest(
            path="index.html",
            steps=[Step(do="click", target="button"), Step(do="expect_text", value="Done")],
            viewports=[Viewport(name="phone", width=390, height=844)],
        ),
    )
    [visit] = seen.visits
    assert (visit.title, visit.viewport.name) == ("Tool", "phone")
    assert [step.ok for step in visit.steps] == [True, True], visit.steps


async def test_status_for_the_system_page(sandbox, sandbox_server):
    async with asyncio.timeout(60):
        while (status := await sandbox.status()).isolation == "unknown":
            await asyncio.sleep(0.5)
    assert status.ok
    assert status.isolation in {"container", "container+landlock"}
    stranger = Sandbox(sandbox_server[0], lambda: "wrong")
    assert "token" in (await stranger.status()).detail
    with pytest.raises(SandboxUnavailable):
        await stranger.exec(JOB, ["true"])
    await stranger.close()


async def test_two_sandboxes_on_one_machine_do_not_share_their_processes(
    sandbox: Sandbox,
) -> None:
    """Both are the same user for the kernel, which counts what a user runs over all containers."""
    many = "for n in $(seq 350); do sleep 8 & done; wait && echo fine"
    with running_sandbox() as (url, token):
        other = Sandbox(url, lambda: token)
        runs = [each.exec(JOB, shell=many) for each in (sandbox, other)]
        assert [done.stdout for done in await asyncio.gather(*runs)] == ["fine\n"] * 2
        await other.close()


async def test_a_program_that_takes_too_many_processes_is_ended(sandbox: Sandbox) -> None:
    done = await sandbox.exec(JOB, shell="for n in $(seq 1000); do sleep 60 & done; wait")
    assert done.too_many_processes
    assert not done.ok
