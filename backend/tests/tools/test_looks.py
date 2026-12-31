"""Writing in the look of a file that was handed over for it."""

from dataclasses import replace

import pytest

from dobby.contract import DeliverableKind, MaterialUse
from dobby.core.canonical import sha256
from dobby.engine.assembly import built_in_tools
from dobby.sandbox.models import ExecResult, FileList, SandboxFile
from dobby.store.tables import DeliverableRow, JobRow
from dobby.tools.base import ToolFailed
from tests.support import looks
from tests.support.rows import job_file

DECK = "# Buses\n\n---\n\n## All of them run\n\n- One\n"


@pytest.fixture
def hand_over(services, job):
    async def call(letter: str, name: str, data: bytes, use=MaterialUse.LOOK) -> str:
        file = await services.files.intake(name, data)
        row = job_file(job.id, file.id, name, letter)
        row.use, row.quotable = use, False
        async with services.database.session() as session:
            session.add(row)
        return file.id

    return call


async def look_of(services, deliverable_id: str) -> str | None:
    async with services.database.session() as session:
        return (await session.get_one(DeliverableRow, deliverable_id)).look_file_id


def test_only_a_job_with_a_look_hears_of_the_argument(services, context) -> None:
    both = [each for each in built_in_tools(services) if each.name == "write_deliverable"]
    for has_look in (False, True):
        ctx = replace(context(), has_look=has_look)
        [offered] = [each for each in both if each.available(ctx)]
        assert ("look" in offered.schema.model_fields) == has_look


async def test_new_slides_take_the_look_that_is_named(services, job, use, hand_over) -> None:
    file_id = await hand_over("A", "brand.pptx", looks.deck())
    said = await use("write_deliverable", filename="t.md", text=DECK, kind="slides", look="a")
    assert said.text.endswith("It has the look of A.")
    [made] = await services.deliverables.of_job(job.id)
    assert made.look == "A"
    assert await look_of(services, made.id) == file_id


async def test_a_promised_look_stays_when_nothing_is_said(services, job, use, hand_over) -> None:
    file_id = await hand_over("A", "brand.pptx", looks.deck())
    made = await services.deliverables.create(job.id, DeliverableKind.SLIDES, "Buses", "t.md")
    await services.deliverables.promise(job.id, made.id, look_file_id=file_id)
    said = await use("write_deliverable", filename="t.md", text=DECK)
    assert said.text.endswith("It has the look of A.")
    assert await look_of(services, made.id) == file_id


async def test_a_look_that_cannot_be_used_is_refused_before_anything_is_stored(
    services, job, use, hand_over
) -> None:
    await hand_over("A", "brand.pptx", looks.deck())
    await hand_over("B", "facts.txt", b"Seven buses.", MaterialUse.FACTS)
    await services.deliverables.create(job.id, DeliverableKind.DOCUMENT, "Report", "r.md")
    for letter, says in (("B", "You can use: A"), ("Z", "You can use: A"), ("A", "A is slides")):
        with pytest.raises(ToolFailed, match=says):
            await use("write_deliverable", filename="r.md", text="# Report\n\nText.", look=letter)
    with pytest.raises(ToolFailed, match="A is slides"):
        await use("write_deliverable", filename="new.md", text="Text.", kind="document", look="A")
    [report] = await services.deliverables.of_job(job.id)
    assert (report.current_version, await look_of(services, report.id)) == (0, None)


async def test_what_cannot_be_read_is_told_to_whoever_writes(use, hand_over) -> None:
    await hand_over("A", "brand.pptx", b"nothing that opens")
    said = await use("write_deliverable", filename="t.md", text=DECK, kind="slides", look="A")
    assert "It has the look" not in said.text
    assert "Stored" in said.text


async def test_a_page_gets_the_colours_and_no_promise_of_a_check(use, hand_over) -> None:
    await hand_over("A", "brand.pptx", looks.deck())
    said = await use(
        "write_deliverable",
        filename="p.html",
        text="<!doctype html><html lang=en><title>Buses</title><h1>Buses</h1></html>",
        look="A",
    )
    assert "Nobody checks whether a page has the look of A" in said.text


async def exposure(services, job) -> tuple[bool, bool]:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        return row.read_private, row.read_untrusted


async def test_the_words_of_a_look_count_as_read_once_a_program_can_see_them(
    services, job, use, hand_over, monkeypatch
) -> None:
    """Its masters may say something, and the base that programs start from keeps that."""
    await hand_over("A", "brand.pptx", looks.deck())
    assert await exposure(services, job) == (False, False)
    there = {}

    async def nothing_yet(_: str) -> FileList:
        return FileList(files=[], total_bytes=0)

    async def put(_: str, path: str, data: bytes) -> SandboxFile:
        there[path] = await exposure(services, job)
        return SandboxFile(path=path, size=len(data), sha256=sha256(data))

    async def runs(*_, **__) -> ExecResult:
        return ExecResult(run_id="r", exit_code=0, stdout="", stderr="")

    monkeypatch.setattr(services.sandbox, "list", nothing_yet)
    monkeypatch.setattr(services.sandbox, "put", put)
    monkeypatch.setattr(services.sandbox, "exec", runs)
    await use("run_code", code="1")
    assert there == {"looks/A/base.pptx": (True, True)}


async def test_so_does_looking_at_a_page_that_has_them(
    services, job, context, use, hand_over, monkeypatch
) -> None:
    await hand_over("A", "brand.pptx", looks.deck())
    await use("write_deliverable", filename="t.md", text=DECK, kind="slides", look="A")
    assert await exposure(services, job) == (False, False)

    async def drawn(*_, **__) -> int:
        return 1

    async def page(*_, **__) -> str:
        return await services.blobs.put(looks.logo())

    monkeypatch.setattr(services.deliverables, "render", drawn)
    monkeypatch.setattr(services.deliverables, "page", page)
    [look_at] = [each for each in built_in_tools(services) if each.name == "look_at"]
    ctx = replace(context(), sees=True, to_see=True)
    await look_at(ctx, look_at.schema.model_validate({"name": "t.md"}))
    assert await exposure(services, job) == (True, True)
