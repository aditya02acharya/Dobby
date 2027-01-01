"""Handing in a page: it is tried first, in the real sandbox, and given back at most twice."""

from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest
from pydantic import SecretStr

from dobby.contract import DeliverableKind
from dobby.core.errors import Invalid
from dobby.services import Services, build_services
from dobby.store.tables import JobRow, MessageKind, MessageRow, RoundRow, ToolCallRow
from dobby.tools.base import ToolFailed

GOOD = (
    '<!doctype html><html lang="en"><title>Buses</title><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width"><main><h1>104 buses</h1></main></html>'
)
BROKEN = GOOD.replace("</main>", "</main><script>nothing.here()</script>")


@pytest.fixture
async def services(
    request: pytest.FixtureRequest, settings: Any, clock: Any
) -> AsyncGenerator[Services]:
    """With a real sandbox, unless the test is about having none."""
    if "no_sandbox" in request.node.name:
        settings = settings.model_copy(update={"sandbox_url": "http://127.0.0.1:9"})
    else:
        url, token = request.getfixturevalue("sandbox_server")
        update = {"sandbox_url": url, "sandbox_token": SecretStr(token)}
        settings = settings.model_copy(update=update)
    services = build_services(settings, clock)
    await services.prepare()
    yield services
    await services.close()


@pytest.fixture
def hand_in(services: Services, job: JobRow, use: Callable[..., Any]) -> Callable[..., Any]:
    """Submits, and keeps what came back, as the engine does. The round is that of the job."""
    numbers = iter(range(1, 100))

    async def submit() -> str:
        try:
            said = (await use("submit")).text
        except ToolFailed as refused:
            said = refused.message
        number, now = next(numbers), services.clock.now()
        async with services.database.session() as session:
            turn = MessageRow(
                job_id=job.id,
                strand_id="str_1",
                position=number,
                role="assistant",
                kind=MessageKind.SAID,
                raw={},
                step=number,
                created_at=now,
            )
            session.add(turn)
            await session.flush()
            session.add(
                ToolCallRow(
                    job_id=job.id,
                    number=number,
                    strand_id="str_1",
                    message_id=turn.id,
                    call_id=f"c{number}",
                    step=number,
                    tool="submit",
                    arguments={},
                    effect=False,
                    result=said,
                    started_at=now,
                )
            )
        return said

    return submit


async def write(services: Services, job: JobRow, html: str) -> None:
    known = await services.deliverables.of_job(job.id)
    page = known[0] if known else None
    if page is None:
        page = await services.deliverables.create(
            job.id, DeliverableKind.ANSWER, "Buses", "buses.html"
        )
    await services.deliverables.write(job.id, page.id, html.encode())


async def test_a_sound_page_is_handed_in_at_once(services, job, hand_in) -> None:
    await write(services, job, GOOD)
    assert (await hand_in()).startswith("Handed in for checking.")


async def test_a_broken_page_comes_back_twice_and_then_goes_to_the_checks(
    services, job, hand_in
) -> None:
    await write(services, job, BROKEN)
    first, second, third = [await hand_in() for _ in range(3)]
    assert first.startswith("Not handed in yet.")
    assert "buses.html: MEND: " in first
    assert "nothing is not defined" in first
    assert "buses-words.md" not in first
    assert "with write_deliverable as buses-words.md" in second
    assert third.startswith("Handed in for checking.")
    async with services.database.session() as session:  # somebody asks for more
        row = await session.get_one(JobRow, job.id)
        row.round += 1
        services.clock.advance(3600)
        now = services.clock.now()
        session.add(RoundRow(job_id=job.id, number=row.round, opened_at=now, by="Ann", model="m"))
    assert (await hand_in()).startswith("Not handed in yet."), "a new round counts anew"


async def test_a_source_number_nobody_recorded_is_refused(services, job, hand_in) -> None:
    await write(services, job, GOOD.replace("<h1>", '<h1 data-c="c9">'))
    assert "data-c names c9, which is no number that cite returned here" in await hand_in()


async def test_no_sandbox_keeps_no_page_from_being_handed_in(services, job, hand_in) -> None:
    await write(services, job, BROKEN)
    assert (await hand_in()).startswith("Handed in for checking.")


async def test_no_sandbox_is_needed_to_look_up_a_source_number(services, job, hand_in) -> None:
    await write(services, job, GOOD.replace("<h1>", '<h1 data-c="c9">'))
    assert "data-c names c9" in await hand_in()


async def test_a_page_that_cannot_be_finished_goes_to_the_checks_no_sandbox(
    services, job, hand_in, monkeypatch
) -> None:
    async def too_large(*_: Any) -> bytes:
        raise Invalid("It is too large to be finished.")

    await write(services, job, GOOD)
    monkeypatch.setattr(services.deliverables, "finished", too_large)
    assert (await hand_in()).startswith("Handed in for checking.")
