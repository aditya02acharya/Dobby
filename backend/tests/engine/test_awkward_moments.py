"""Things that happen at a moment nobody would choose. Each of these once went wrong."""

import asyncio
from collections.abc import Callable
from typing import Any

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.request import ToolCall

from dobby.contract import (
    ActionDecision,
    ActionStatus,
    CommandKind,
    CommandTiming,
    JobStatus,
)
from dobby.engine import triage as triage_phase
from dobby.store.tables import StrandRow, ToolCallRow
from tests.support.smtp import MailServer

from .harness import MODEL, Engine
from .script import Reply, Script, submits, use, writes
from .test_whole_jobs import GOOD, substantial, writes_then_submits


async def use_small_model(engine: Engine, model: str) -> None:
    settings = await engine.services.preferences.get()
    settings.small_model = f"{engine.gateway_id}/{model}"
    await engine.services.preferences.put(settings, engine.owner.name)


async def test_an_approval_during_the_last_step_is_carried_out(
    engine: Engine, script: Script, mail: MailServer
) -> None:
    def work(request):
        if not request.results("propose_email"):
            return use(
                request, "propose_email", to=["ann@example.com"], subject="Buses", body="104"
            )
        if not request.results("write_deliverable"):
            return writes(request, GOOD)
        return submits(request).delivered(seconds=1.5)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def about_to_submit() -> bool:
        return len(script.work_requests) == 3

    await engine.until(about_to_submit)
    (action,) = await engine.services.actions.of_job(job_id)
    yes = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await engine.services.actions.decide(action.id, yes, engine.owner)
    outcome = await engine.until_done(job_id)
    (action,) = await engine.services.actions.of_job(job_id)
    assert action.status == ActionStatus.CONFIRMED, action.receipt
    assert len(mail.messages) == 1
    assert outcome.status == JobStatus.COMPLETE


async def test_a_mistake_while_taking_over_does_not_spin(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(job_id: str) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(engine.services.budget, "recover", broken)
    script.work = writes_then_submits()
    engine.start()
    job_id = await engine.add_job()

    async def waits() -> bool:
        return (await engine.job(job_id)).wake_at is not None

    try:
        async with asyncio.timeout(3):
            await engine.until(waits)
    except TimeoutError:
        pass
    job = await engine.job(job_id)
    assert job.epoch <= 2, f"claimed {job.epoch} times in three seconds"
    assert "Trying again" in job.activity
    monkeypatch.undo()
    engine.clock.advance(60)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


def gone(request) -> Reply:
    raise GatewayError(404, "No such model")


@pytest.mark.parametrize("small", ["mock/gone", "mock/priceless"])
async def test_the_model_for_small_tasks_is_not_needed(
    engine: Engine, script: Script, small: str
) -> None:
    script.work = writes_then_submits()
    await use_small_model(engine, small)
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_a_triage_that_is_repeated_promises_nothing_twice(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    script.triage = substantial()
    original: Callable[..., Any] = triage_phase._store
    failed = []

    async def breaks_once(*arguments: Any) -> None:
        if not failed:
            failed.append(True)
            script.triage = substantial(deliverables=[{"kind": "document", "title": "Report"}])
            raise ZeroDivisionError
        await original(*arguments)

    monkeypatch.setattr(triage_phase, "_store", breaks_once)
    script.work = writes_then_submits(filename="report.md")
    engine.start()
    job_id = await engine.add_job()

    async def waits() -> bool:
        return (await engine.job(job_id)).wake_at is not None

    await engine.until(waits)
    engine.clock.advance(60)
    outcome = await engine.until_done(job_id)
    names = [each.filename for each in await engine.services.deliverables.of_job(job_id)]
    assert names == ["report.md"]
    assert outcome.status == JobStatus.COMPLETE


async def test_a_gateway_that_repeats_the_ids_of_calls(engine: Engine, script: Script) -> None:
    """Some count from call_0 in every turn. An overtaken call still needs its answer."""

    def numbered(reply: Reply) -> Reply:
        calls = tuple(ToolCall(each.name, each.arguments, "call_0") for each in reply.calls)
        return Reply(calls=calls)

    def work(request):
        if len(script.work_requests) == 1:
            return numbered(use(request, "take_note", text="First"))
        if "Stop that" in str(request.messages):
            made = sum(len(message.tool_calls) for message in request.messages)
            assert len(request.results()) == made, "every call needs a result"
            return writes_then_submits()(request)
        assignment = {"title": "Depots", "task": "Find the depots."}
        return numbered(use(request, "delegate", assignments=[assignment]))

    script.work = work
    script.assistant = lambda request: submits(request).delivered(seconds=15)
    engine.start()
    job_id = await engine.add_job()

    async def assistant_at_work() -> bool:
        return any("one assignment" in each.system for each in script.seen)

    await engine.until(assistant_at_work)
    await engine.tell(job_id, CommandKind.STEER, "Stop that", timing=CommandTiming.NOW)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    calls = await engine.rows(ToolCallRow, job_id)
    assert [each.tool for each in calls if each.state in ("pending", "running")] == []


async def test_a_pause_and_a_new_instruction_together(engine: Engine, script: Script) -> None:
    """What the instruction overtook must not be done after the job goes on."""

    def work(request):
        if "In French" not in str(request.messages):
            calls = use(request, "delegate", assignments=[{"title": "All", "task": "Find it all."}])
            return Reply(calls=(*calls.calls, *writes(request, GOOD).calls))
        return writes_then_submits("104 bus électriques.")(request)

    script.work = work
    script.assistant = lambda request: submits(request).delivered(seconds=2)
    engine.start()
    job_id = await engine.add_job()

    async def assistant_at_work() -> bool:
        return any("one assignment" in each.system for each in script.seen)

    await engine.until(assistant_at_work)
    await engine.tell(job_id, CommandKind.PAUSE)
    await engine.until_status(job_id, JobStatus.PAUSED)
    await engine.tell(job_id, CommandKind.STEER, "In French", timing=CommandTiming.NOW)
    await engine.tell(job_id, CommandKind.RESUME)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 1, "what was overtaken must not be stored"


async def test_nobody_is_at_work_after_the_job_has_ended(engine: Engine, script: Script) -> None:
    script.work = writes_then_submits()
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    assert [each.status for each in await engine.rows(StrandRow, job_id)] == ["done"]


async def test_an_instruction_while_the_request_is_read(engine: Engine, script: Script) -> None:
    """It changes what is wanted, so the brief must know it."""
    script.triage = substantial()
    script.work = writes_then_submits(filename="bus-report.md")
    seen = []
    respond = script._respond

    def slow_triage(request):
        reply = respond(request)
        if request.wants("mode", "deliverables"):
            seen.append(str(request.messages) + request.system)
            return reply.delivered(seconds=1.0 if len(seen) == 1 else 0)
        return reply

    script._respond = slow_triage  # ty: ignore[invalid-assignment]
    engine.start()
    job_id = await engine.add_job()

    async def reading() -> bool:
        return bool(seen)

    await engine.until(reading)
    await engine.tell(job_id, CommandKind.STEER, "Only trams", timing=CommandTiming.NOW)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert "Only trams" in seen[-1]
