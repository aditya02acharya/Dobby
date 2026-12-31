"""Pictures in a conversation: what models that see and models that do not are sent."""

import io
from typing import Any

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.model import Model
from mock_gateway.scenarios.faults import context_exceeded
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway
from PIL import Image

from dobby.contract import DeliverableKind, JobStatus
from dobby.core.tokens import PICTURE_TOKENS, message_tokens
from dobby.engine.pictures import attached, message, named, shown_in, stored
from dobby.store.tables import JobRow, MaterialPartRow, StrandRow, ToolCallRow
from dobby.tools.base import Picture

from .harness import Engine
from .script import Script, submits, use, writes
from .test_material import add_job, handed

ROOM = 90_000


def brought(number: int) -> list[Picture]:
    return [Picture(f"{n}" * 8, "image/jpeg", f"Page {n} of B") for n in range(number)]


def test_the_pictures_of_a_turn_are_in_one_message() -> None:
    shown = message(brought(2), ROOM, sees=True)
    assert shown is not None
    assert shown["role"] == "user"
    assert shown_in(shown) == {"0" * 8, "1" * 8}


def test_a_picture_costs_the_same_whatever_its_size() -> None:
    seen, told = (message(brought(1), ROOM, sees=sees) for sees in (True, False))
    assert seen is not None
    assert told is not None
    extra = message_tokens(seen) - message_tokens(told)
    assert PICTURE_TOKENS * 0.95 < extra < PICTURE_TOKENS * 1.05


def test_who_does_not_see_is_told_so_and_gets_the_words() -> None:
    shown = message(brought(1), ROOM, sees=False)
    assert shown is not None
    assert shown_in(shown) == set()
    assert "this model cannot see" in shown["content"]
    assert "Page 0 of B" in shown["content"]


def test_many_pictures_leave_room_for_the_work() -> None:
    many = message(brought(9), ROOM, sees=True)
    assert many is not None
    assert shown_in(many) == {f"{n}" * 8 for n in range(1, 9)}, "the last of them"
    assert "Page 0 of B (no room for it)" in str(many["content"])
    small = message(brought(9), 9_000, sees=True)
    assert small is not None
    assert len(shown_in(small)) == 1
    tight = message(brought(9), 1_000, sees=True)
    assert tight is not None
    assert "no room" in tight["content"]


def test_after_a_cut_a_picture_is_only_named() -> None:
    seen = message(brought(1), ROOM, sees=True)
    assert seen is not None
    before = named(seen)
    assert "Page 0 of B" in before["content"]
    assert "no longer shown" in before["content"]
    assert named(before) == before
    assert "this model cannot see" in named(seen, sees=False)["content"]


# --- whole jobs ---------------------------------------------------------------------------------


@pytest.fixture
def gateway_url(script: Script):
    def model(name: str, **card) -> Model:
        return Model(name, name, "Follows the script of a test.", script.respond, **card)

    models = [
        model("mock/engine"),
        model("mock/sees", vision=True),
        model("mock/sees-review", vision=True),
        model("mock/sees-responses", vision=True, wires=("responses",)),
    ]
    with running_gateway(MockSettings(slow_seconds=20), models) as url:
        yield url


@pytest.fixture
async def photo(engine: Engine) -> Any:
    image = Image.new("RGB", (3_000, 2_000), "red")
    exif = Image.Exif()
    exif[0x010F] = "A camera that knows the place"
    raw = io.BytesIO()
    image.save(raw, "JPEG", exif=exif)
    return await handed(engine, "plan.jpg", raw.getvalue())


def looks(request) -> Any:
    if not request.results("look_at"):
        return use(request, "look_at", name="A", question="What colour is it?")
    if not request.results("write_deliverable"):
        return writes(request, "The plan is red.")
    return submits(request)


@pytest.mark.parametrize("model", ["mock/sees", "mock/sees-responses"])
async def test_the_picture_is_in_the_next_question(
    engine: Engine, script: Script, photo: Any, model: str
) -> None:
    script.work = looks
    job_id = await add_job(
        engine, "What is on the plan?", photo, model=f"{engine.gateway_id}/{model}"
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    before, after, *_ = script.work_requests
    assert not any(each.images for each in before.messages)
    assert sum(each.images for each in after.messages) == 1
    (call,) = [c for c in await engine.rows(ToolCallRow, job_id) if c.tool == "look_at"]
    (kept,) = call.data["pictures"]
    data = await engine.services.blobs.get(kept["sha256"])
    assert b"knows the place" not in data
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (1_600, 1_067)
    (part,) = await engine.rows(MaterialPartRow, job_id)
    assert (part.how, part.start, part.end) == ("looked", 1, 1)
    (given,) = await engine.services.materials.of_job(job_id)
    assert given.covered.words == "All of it"


async def test_changing_to_a_model_that_does_not_see_in_mid_job(
    engine: Engine, script: Script, photo: Any
) -> None:
    async def change() -> None:
        async with engine.services.database.session() as session:
            job = await session.get_one(JobRow, job_id)
            job.model = f"{engine.gateway_id}/mock/engine"
            for strand in await engine.rows(StrandRow, job_id):
                (await session.get_one(StrandRow, strand.id)).model = job.model

    script.work = lambda request: (
        looks(request)
        if not request.results("look_at") or request.model == "mock/engine"
        else use(request, "open_point", text="Which plan?", assumption="A", impact="little")
    )
    job_id = await add_job(
        engine, "What is on the plan?", photo, model=f"{engine.gateway_id}/mock/sees"
    )
    supervisor = engine.start()

    async def seen() -> bool:
        return any(sum(m.images for m in r.messages) for r in script.work_requests)

    await engine.until(seen)
    supervisor.stop()
    await engine.stop()
    await change()
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status in (JobStatus.COMPLETE, JobStatus.PARTIAL), outcome
    last = script.work_requests[-1]
    assert not any(each.images for each in last.messages)


async def test_a_model_that_turns_out_not_to_see(
    engine: Engine, script: Script, photo: Any
) -> None:
    """Its gateway said that it did."""

    def work(request):
        if any(each.images for each in request.messages):
            raise GatewayError(404, "No endpoints found that support image input")
        return looks(request)

    script.work = work
    job_id = await add_job(
        engine, "What is on the plan?", photo, model=f"{engine.gateway_id}/mock/sees"
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert await engine.rows(MaterialPartRow, job_id) == [], "nobody looked at it"
    assert any("this model cannot see" in m.text for m in script.work_requests[-1].messages)


async def test_a_model_that_turns_out_not_to_see_and_looks_again_at_once(
    engine: Engine, script: Script, photo: Any
) -> None:
    """The review model looks for it from the very step in which that came out."""

    def work(request):
        if any(each.images for each in request.messages):
            raise GatewayError(404, "No endpoints found that support image input")
        if len(request.results("look_at")) < 2:
            return use(request, "look_at", name="A", question="What colour is it?")
        return looks(request)

    script.work = work
    at = f"{engine.gateway_id}/mock"
    job_id = await add_job(
        engine, "What is on the plan?", photo, model=f"{at}/sees", review_model=f"{at}/sees-review"
    )
    engine.start()
    await engine.until_done(job_id)
    first, second = [c for c in await engine.rows(ToolCallRow, job_id) if c.tool == "look_at"]
    assert first.data["pictures"]
    assert "as mock/sees-review saw it" in second.result


async def test_a_model_that_neither_reads_so_much_nor_sees(
    engine: Engine, script: Script, photo: Any
) -> None:
    """Three times too long, and only then does its gateway say that it takes no pictures."""
    refused = 0

    def work(request):
        nonlocal refused
        if any(each.images for each in request.messages):
            refused += 1
            if refused < 4:
                context_exceeded(request)
            raise GatewayError(404, "No endpoints found that support image input")
        return looks(request)

    script.work = work
    job_id = await add_job(
        engine, "What is on the plan?", photo, model=f"{engine.gateway_id}/mock/sees"
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert refused == 4


async def test_the_review_model_looks_for_one_that_does_not_see(
    engine: Engine, script: Script, photo: Any
) -> None:
    script.work = looks
    job_id = await add_job(
        engine, "What is on the plan?", photo, review_model=f"{engine.gateway_id}/mock/sees"
    )
    engine.start()
    await engine.until_done(job_id)
    (call,) = [c for c in await engine.rows(ToolCallRow, job_id) if c.tool == "look_at"]
    assert "The picture A, as mock/sees saw it" in call.result
    assert "<outside" in call.result
    assert "can be quoted" in call.result
    (asked,) = [r for r in script.seen if any(m.images for m in r.messages)]
    assert "What colour is it?" in asked.last_user
    assert "look" in (await engine.job(job_id)).prompt_versions
    [seen] = await engine.rows(MaterialPartRow, job_id)
    assert (seen.how, seen.start, seen.end) == ("looked", 1, 1)


async def test_without_anybody_who_sees_there_is_no_such_tool(
    engine: Engine, script: Script, photo: Any
) -> None:
    script.work = lambda r: submits(r) if r.results("write_deliverable") else writes(r, "Red.")
    job_id = await add_job(engine, "What is on the plan?", photo)
    engine.start()
    await engine.until_done(job_id)
    assert not any(r.offers("look_at") for r in script.work_requests)


async def test_the_guide_for_pages_is_there_only_when_one_is_promised(
    engine: Engine, script: Script
) -> None:
    script.work = lambda r: submits(r) if r.results("write_deliverable") else writes(r, "Red.")
    script.triage = {
        "mode": "substantial",
        "title": "x",
        "deliverables": [{"kind": DeliverableKind.INTERACTIVE, "title": "Lesson"}],
    }
    engine.start()
    lesson = await engine.add_job("Teach percentages")
    await engine.until_done(lesson)
    assert "inline-libs" in script.work_requests[0].system
    assert "interactive_page" in (await engine.job(lesson)).prompt_versions
    script.seen.clear()
    script.triage = {"mode": "direct", "title": "A question"}
    other = await engine.add_job("How many buses?")
    await engine.until_done(other)
    assert "inline-libs" not in script.work_requests[0].system


async def test_a_picture_that_is_no_longer_stored(engine: Engine) -> None:
    gone = Picture("0" * 64, "image/jpeg", "Page 1 of B")
    assert stored([]) == {}
    shown = message([gone], ROOM, sees=True)
    assert shown is not None
    (sent,) = await attached(engine.services.blobs, [shown])
    assert "no longer stored" in str(sent["content"])
