"""What people see while a job runs, and what the agent hears when they step in."""

import asyncio
from collections.abc import AsyncGenerator
from typing import Any

import pytest

from dobby.contract import CheckStatus, ClauseEdit, JobStatus, LiveEvent, VersionCreate
from dobby.store.tables import CheckRow, ClauseRow, DecisionRow

from .harness import Engine
from .script import Script, in_text, said_in_text, submits, use, writes
from .test_whole_jobs import GOOD, substantial, writes_then_submits

type Shown = list[dict[str, Any]]

LONG = "\n\n".join(f"Depot {number} holds {number + 3} electric buses." for number in range(60))


@pytest.fixture
async def drafts(engine: Engine) -> AsyncGenerator[Shown]:
    """Every snapshot of text being written, as a browser would get it."""
    shown: Shown = []

    async def listen() -> None:
        async for event in engine.services.events.stream(0):
            if isinstance(event, LiveEvent) and event.kind == "draft":
                shown.append(event.data)

    listening = asyncio.create_task(listen())
    yield shown
    listening.cancel()
    await asyncio.gather(listening, return_exceptions=True)


@pytest.mark.parametrize("model", ["mock/engine", "mock/responses"])
async def test_a_deliverable_is_shown_while_it_is_written(
    engine: Engine, script: Script, drafts: Shown, model: str
) -> None:
    script.triage = substantial()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, LONG, "bus-report.md").delivered(seconds=1.5)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job(model=f"{engine.gateway_id}/{model}")
    await engine.until_done(job_id)
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    unfinished = [each for each in drafts if 0 < len(each["text"]) < len(LONG)]
    assert unfinished, "it must be visible before it is complete"
    assert all(LONG.startswith(each["text"]) for each in unfinished)
    assert {each["deliverable_id"] for each in unfinished} == {deliverable.id}


async def test_a_model_without_tool_calling_shows_what_it_writes_too(
    engine: Engine, script: Script, drafts: Shown
) -> None:
    script.triage = substantial()

    def work(request):
        if not said_in_text(request, "write_deliverable"):
            return in_text("write_deliverable", filename="bus-report.md", text=LONG).delivered(
                seconds=1.5
            )
        return in_text("submit")

    script.in_text = work
    engine.start()
    job_id = await engine.add_job(model=f"{engine.gateway_id}/mock/toolless")
    await engine.until_done(job_id)
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    unfinished = [each for each in drafts if 0 < len(each["text"]) < len(LONG)]
    assert unfinished, "it must be visible before it is complete"
    assert all(LONG.startswith(each["text"]) for each in unfinished)
    assert {each.get("deliverable_id") for each in unfinished} == {deliverable.id}


async def test_activity_says_what_happens(engine: Engine, script: Script) -> None:
    said: list[str] = []

    def work(request):
        if not request.results("search_web"):
            return use(request, "search_web", query="Velmora electric buses in service")
        if not request.results("open_page"):
            found = request.results("search_web")[0].text
            url = next(word for word in found.split() if "/audit" in word)
            return use(request, "open_page", url=url)
        return writes_then_submits()(request)

    async def listen() -> None:
        async for event in engine.services.events.stream(0):
            if isinstance(event, LiveEvent) and event.kind == "activity":
                said.append(event.data["activity"])

    listening = asyncio.create_task(listen())
    script.work = work
    engine.start()
    await engine.until_done(await engine.add_job())
    listening.cancel()
    await asyncio.gather(listening, return_exceptions=True)
    assert any("Velmora electric buses in service" in each for each in said), said
    assert not [each for each in said if "think" in each.lower() or "tool" in each.lower()], said


async def test_a_changed_line_of_the_brief(engine: Engine, script: Script) -> None:
    """Its check no longer counts, and the agent hears exactly what is different."""
    script.triage = substantial()
    edited = asyncio.Event()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "bus-report.md")
        if not edited.is_set():
            return use(request, "take_note", text="Waiting for the person").delivered(seconds=0.2)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def written() -> list[ClauseRow]:
        return [
            each for each in await engine.rows(ClauseRow, job_id) if len(script.work_requests) > 1
        ]

    (clause,) = await engine.until(written)
    edit = ClauseEdit(text="State how many buses are electric in 2026")
    await engine.services.briefs.edit(job_id, clause.id, edit, engine.owner)
    edited.set()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    said = "\n".join(each.text for each in script.work_requests[-1].messages)
    assert "The person changed the brief:" in said
    assert "in 2026" in said
    checks = await engine.rows(CheckRow, job_id)
    assert {each.status for each in checks} == {CheckStatus.PASSED}


async def test_an_edit_of_a_deliverable_is_passed_on(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    edited = asyncio.Event()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "bus-report.md")
        if not edited.is_set():
            return use(request, "take_note", text="Waiting for the person").delivered(seconds=0.2)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def written() -> Any:
        found = await engine.services.deliverables.of_job(job_id)
        return found and found[0].current_version and found[0]

    deliverable = await engine.until(written)
    theirs = VersionCreate(
        text="Velmora has 104 electric buses in passenger service.", base_version=1
    )
    await engine.services.deliverables.edit(job_id, deliverable.id, theirs, engine.owner)
    edited.set()
    await engine.until_done(job_id)
    said = "\n".join(each.text for each in script.work_requests[-1].messages)
    assert "changed Bus report.md" in said or "edited Bus report.md" in said, said[-3_000:]
    assert f"Keep word for word: “{theirs.text}”" in said, "and between two cuts as well"
    assert (await engine.text(job_id, "Bus report.md")).strip() == theirs.text


async def test_limits_in_the_request_are_enforced(engine: Engine, script: Script) -> None:
    """They can only narrow what is allowed, and one that was made up is not believed."""
    request = "Write a report on buses. Spend at most $3 and use only the files I gave you."
    script.triage = substantial(
        limits=[
            {"field": "budget_usd", "value": "3", "words": "Spend at most $3"},
            {
                "field": "source_mode",
                "value": "supplied_only",
                "words": "use only the files I gave you",
            },
            {"field": "working_minutes", "value": "5", "words": "in five minutes"},
        ]
    )
    script.work = writes_then_submits(filename="bus-report.md")
    engine.start()
    job_id = await engine.add_job(request)
    await engine.until_done(job_id)
    limits = await engine.services.policy.effective(job_id)
    assert limits.budget_usd == 3
    assert limits.source_mode == "supplied_only"
    assert limits.working_minutes != 5
    offered = {tool.name for tool in script.work_requests[0].tools}
    assert "read_file" in offered
    assert not {"search_web", "open_page"} & offered
    clauses = [each.text for each in await engine.rows(ClauseRow, job_id)]
    assert "Spend at most $3" in clauses
    assert not await engine.rows(DecisionRow, job_id), "nobody said five minutes, so nobody hears"
