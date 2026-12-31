"""Looking at pages and pictures, and trying out pages, in the real sandbox."""

import io
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import replace
from typing import Any

import pytest
from mock_gateway.scenarios.lesson import page
from PIL import Image
from pydantic import SecretStr

from dobby.contract import DeliverableKind, MaterialUse
from dobby.core.tokens import text_tokens
from dobby.engine.assembly import built_in_tools
from dobby.sandbox.errors import SandboxUnavailable
from dobby.services import Services, build_services
from dobby.store.tables import JobRow
from dobby.tools.base import ToolFailed, ToolResult
from dobby.tools.seeing import as_picture
from tests.support import documents
from tests.support.rows import job_file

type Give = Callable[..., Awaitable[str]]
type Use = Callable[..., Awaitable[ToolResult]]

DECK = "# Buses\n\n- 104 electric\n\n---\n\n# Depots\n\n- 16 at Harrow Lane\n"


@pytest.fixture
async def services(settings, clock, sandbox_server) -> AsyncGenerator[Services]:
    url, token = sandbox_server
    reachable = settings.model_copy(update={"sandbox_url": url, "sandbox_token": SecretStr(token)})
    services = build_services(reachable, clock)
    await services.prepare()
    yield services
    await services.close()


@pytest.fixture
def give(services: Services, job: JobRow) -> Give:
    async def add(letter: str, name: str, data: bytes, **changes: Any) -> str:
        file = await services.files.intake(name, data)
        async with services.database.session() as session:
            item = job_file(job.id, file.id, name, letter)
            for field, value in changes.items():
                setattr(item, field, value)
            session.add(item)
        return file.id

    return add


@pytest.fixture
def use(services: Services, context: Any) -> Use:
    tools = {tool.name: tool for tool in built_in_tools(services)}
    count = iter(range(1, 100))

    async def call(tool_name: str, /, **arguments: Any) -> ToolResult:
        tool = tools[tool_name]
        ctx = replace(context(f"tcl_{next(count)}"), sees=True, to_see=True)
        assert tool.available(ctx)
        return await tool(ctx, tool.schema.model_validate(arguments))

    return call


@pytest.fixture
def deliver(services: Services, job: JobRow) -> Callable[..., Awaitable[str]]:
    async def write(kind: DeliverableKind, filename: str, text: str) -> str:
        made = await services.deliverables.create(job.id, kind, "Result", filename)
        await services.deliverables.write(job.id, made.id, text.encode())
        return made.id

    return write


async def size_of(services: Services, result: ToolResult) -> tuple[int, int]:
    (picture,) = result.pictures
    assert picture.media_type == "image/jpeg"
    with Image.open(io.BytesIO(await services.blobs.get(picture.sha256))) as image:
        return image.size


async def test_a_page_of_the_finished_deck(services, use, deliver) -> None:
    await deliver(DeliverableKind.SLIDES, "board.md", DECK)
    result = await use("look_at", name="board.md", page=2)
    assert result.text == "Page 2 of 2 of board.md, version 1 follows as a picture."
    assert text_tokens(result.text) < 30
    width, height = await size_of(services, result)
    assert 1.6 < width / height < 1.9
    assert "looked" not in result.data
    with pytest.raises(ToolFailed, match="has 2 pages"):
        await use("look_at", name="board.md", page=3)


async def test_a_scanned_letter_and_a_picture_in_a_project(services, give, use) -> None:
    scan = await give("A", "letter.pdf", documents.scanned("", "", ""))
    result = await use("look_at", name="A", page=3)
    assert "Page 3 of 3 of A" in result.text
    assert "say so where it matters" in result.text
    (picture,) = result.pictures
    page = {"file_id": scan, "member": "", "page": 3, "sha256": picture.sha256}
    assert result.data["looked"] == page
    await size_of(services, result)
    with pytest.raises(Exception, match="It has 3 pages, so there is no page 4"):
        await use("look_at", name="A", page=4)

    plan = io.BytesIO()
    Image.new("RGBA", (300, 200)).save(plan, "PNG")
    await give("B", "shop.zip", documents.zipped({"plan.png": plan.getvalue(), "a.py": "1"}))
    inside = await use("look_at", name="B/plan.png")
    assert await size_of(services, inside) == (300, 200)
    with pytest.raises(ToolFailed, match="no pages to look at"):
        await use("look_at", name="B/a.py")


async def test_reading_a_picture_leads_to_looking_at_it(give, use) -> None:
    photo = io.BytesIO()
    Image.new("RGB", (30, 20)).save(photo, "JPEG")
    await give("A", "receipt.jpg", photo.getvalue())
    with pytest.raises(ToolFailed, match="Look at it with look_at and A"):
        await use("read_file", name="A")
    with pytest.raises(ToolFailed, match="Write the statement without a marker"):
        await use("cite", statement="It cost 16.80.", kind="calculation", follows_from=["A"])


async def test_a_photograph_called_pdf_is_looked_at(services, give, use) -> None:
    photo = io.BytesIO()
    Image.new("RGB", (30, 20)).save(photo, "JPEG")
    await give("A", "scan.pdf", photo.getvalue())
    assert await size_of(services, await use("look_at", name="A")) == (30, 20)


async def test_the_pages_of_a_scan_in_one_picture_file(services, give, use) -> None:
    pages = [Image.new("L", size, 255) for size in ((200, 300), (300, 200))]
    scan = io.BytesIO()
    pages[0].save(scan, "TIFF", save_all=True, append_images=pages[1:])
    await give("A", "fax.tif", scan.getvalue())
    result = await use("look_at", name="A", page=2)
    assert "Page 2 of 2 of A" in result.text
    assert await size_of(services, result) == (300, 200)


async def test_a_picture_is_no_program_and_fine_greys_stay_grey(services) -> None:
    drawing = io.BytesIO()
    Image.new("RGB", (30, 30)).save(drawing, "EPS")  # Pillow would give it to Ghostscript
    with pytest.raises(ToolFailed, match="could not be opened"):
        await as_picture(services.blobs, drawing.getvalue(), "The picture A")

    scan = io.BytesIO()
    Image.new("I;16", (30, 30), 40_000).save(scan, "PNG")
    picture = await as_picture(services.blobs, scan.getvalue(), "The picture A")
    with Image.open(io.BytesIO(await services.blobs.get(picture.sha256))) as seen:
        assert seen.getpixel((5, 5)) == (156, 156, 156)


async def test_a_photo_stands_upright_and_tells_nothing_of_its_camera(services) -> None:
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Camera of Ann"  # turned by a quarter, and its maker
    photo = io.BytesIO()
    Image.new("RGB", (4000, 2000)).save(photo, "JPEG", exif=exif)
    picture = await as_picture(services.blobs, photo.getvalue(), "The picture A")
    data = await services.blobs.get(picture.sha256)
    assert b"Ann" not in data
    with Image.open(io.BytesIO(data)) as seen:
        assert seen.size == (800, 1600)


async def test_what_is_there_for_its_look_only_is_not_opened(give, use) -> None:
    await give("A", "deck.pdf", documents.pdf("x"), use=MaterialUse.LOOK, quotable=False)
    with pytest.raises(ToolFailed, match="here for its look"):
        await use("look_at", name="A")


async def test_something_that_only_calls_itself_a_picture(give, use) -> None:
    await give("A", "plan.png", b"not a picture")
    with pytest.raises(ToolFailed, match="could not be opened as a picture"):
        await use("look_at", name="plan.png")


async def test_a_page_for_use_on_a_desktop_and_a_phone(services, use, deliver) -> None:
    await deliver(DeliverableKind.INTERACTIVE, "lesson.html", page())
    desktop = await use("look_at", name="lesson.html")
    phone = await use("look_at", name="lesson.html", page=2)
    assert "on a desktop" in desktop.text
    assert "on a phone" in phone.text
    assert (await size_of(services, desktop))[0] > (await size_of(services, phone))[0]


async def test_trying_every_control_of_a_page_for_use(services, use, job) -> None:
    broken = page().replace("addEventListener('click', () => print())", "onclick = () => nope()")
    await services.sandbox.put(job.id, "lesson.html", broken.encode())
    result = await use("browse_local", path="lesson.html", for_use=True)
    assert "controls tried" in result.text
    assert "'Print' by mouse" in result.text
    assert "nope is not defined" in result.text
    assert [each.words for each in result.pictures] == [
        "The page on a desktop, as it opened",
        "The page on a phone, as it opened",
    ]


async def test_a_control_without_a_turn_is_no_problem_of_the_page(services, use, job) -> None:
    slow = "const end = Date.now() + 9000; while (Date.now() < end); this.textContent += '!'"
    buttons = "".join(f'<button onclick="{slow}">Slow {n}</button>' for n in range(5))
    html = f"<!doctype html><html lang=en><title>x</title><main><h1>x</h1>{buttons}</main></html>"
    await services.sandbox.put(job.id, "slow.html", html.encode())
    result = await use("browse_local", path="slow.html", for_use=True)
    assert "could never be used" not in result.text
    assert "no time to try these in every way" in result.text
    assert "'Slow 4'" in result.text


async def test_a_page_that_was_written_is_opened_by_its_name(services, use, job) -> None:
    await services.sandbox.put(job.id, "deliverables/Lesson.html", page().encode())
    result = await use("browse_local", path="Lesson.html")
    assert "title" in result.text
    with pytest.raises(ToolFailed, match=r"no file 'Leson\.html'"):
        await use("browse_local", path="Leson.html")


async def test_steps_with_a_fresh_page_in_between(services, use, job) -> None:
    await services.sandbox.put(job.id, "lesson.html", page().encode())
    steps = [
        {"do": "check", "target": 'input[value="$30"]'},
        {"do": "expect_value", "target": 'input[value="$30"]', "value": "checked=true"},
        {"do": "reload"},
        {"do": "expect_value", "target": 'input[value="$30"]', "value": "checked="},
    ]
    result = await use("browse_local", path="lesson.html", for_use=True, steps=steps)
    assert result.data["problems"] == 0, result.text
    assert "controls tried" not in result.text
    assert result.pictures[0].words == "The page on a desktop, after the steps"


async def test_a_picture_outlives_a_sandbox_that_cannot_tidy_up(
    services, use, deliver, monkeypatch
) -> None:
    await deliver(DeliverableKind.INTERACTIVE, "lesson.html", page())

    async def away(space: str) -> None:
        raise SandboxUnavailable("The sandbox is away.")

    monkeypatch.setattr(services.sandbox, "clear", away)
    result = await use("look_at", name="lesson.html")
    assert (await size_of(services, result))[0] > 0
