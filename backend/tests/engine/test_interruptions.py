"""What a person says while a job runs, and how fast it takes effect."""

import time
from itertools import count

import pytest

from dobby.contract import (
    ActionDecision,
    ActionStatus,
    CommandKind,
    CommandStatus,
    CommandTiming,
    JobStatus,
)
from dobby.store.tables import CommandRow, MessageRow, ToolCallRow
from tests.support.smtp import MailServer

from .harness import Engine
from .script import Script, submits, use, writes
from .test_whole_jobs import GOOD, substantial, writes_then_submits

SLOW = 15.0  # seconds; far longer than any test here may take


async def mid_call(engine: Engine, script: Script, requests: int = 1) -> None:
    async def asked() -> bool:
        return len(script.work_requests) >= requests

    await engine.until(asked, "the model to be asked")


async def nothing_reserved(engine: Engine, job_id: str) -> None:
    summary = await engine.services.budget.summary(job_id)
    assert summary.reserved_usd == 0, "a cancelled call must be settled"


async def test_cancelling_in_the_middle_of_a_model_call(engine: Engine, script: Script) -> None:
    script.work = lambda request: writes(request, GOOD).delivered(seconds=SLOW)
    engine.start()
    job_id = await engine.add_job()
    await mid_call(engine, script)
    began = time.monotonic()
    await engine.tell(job_id, CommandKind.CANCEL)
    await engine.until_status(job_id, JobStatus.CANCELLED)
    assert time.monotonic() - began < SLOW / 3
    await nothing_reserved(engine, job_id)

    async def applied() -> CommandRow | None:
        (command,) = await engine.rows(CommandRow, job_id)
        return command if command.status == CommandStatus.APPLIED else None

    # The instruction is ticked off just after the job has ended, so that a crash repeats it.
    command = await engine.until(applied, "the instruction to be ticked off")
    assert command.applied_at_step == 1


async def test_pausing_in_the_middle_of_a_model_call_and_resuming(
    engine: Engine, script: Script
) -> None:
    slow = writes_then_submits()
    script.work = lambda request: slow(request).delivered(seconds=SLOW)
    engine.start()
    job_id = await engine.add_job()
    await mid_call(engine, script)
    began = time.monotonic()
    await engine.tell(job_id, CommandKind.PAUSE)
    job = await engine.until_status(job_id, JobStatus.PAUSED)
    assert job.activity.startswith("Paused by ")
    assert time.monotonic() - began < SLOW / 3
    assert job.clock == "stopped"
    script.work = slow
    await engine.tell(job_id, CommandKind.RESUME)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    await nothing_reserved(engine, job_id)


async def test_a_new_instruction_now_replaces_the_call_under_way(
    engine: Engine, script: Script
) -> None:
    def work(request):
        if "In French please" not in str(request.messages):
            return writes(request, GOOD).delivered(seconds=SLOW)
        text = "104 bus électriques roulent à Velmora."
        return writes_then_submits(text)(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await mid_call(engine, script)
    await engine.tell(job_id, CommandKind.STEER, "In French please", timing=CommandTiming.NOW)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert "électriques" in await engine.text(job_id)
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 1, "what the overtaken call wanted must not be stored"


async def test_an_instruction_after_the_step_lets_the_step_end(
    engine: Engine, script: Script
) -> None:
    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD).delivered(seconds=1.5)
        if "Add the date" in str(request.messages) and "2026" not in str(request.messages[-3:]):
            return submits(request)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await mid_call(engine, script)
    await engine.tell(job_id, CommandKind.STEER, "Add the date")
    await engine.until_done(job_id)
    calls = await engine.rows(ToolCallRow, job_id)
    assert [call.tool for call in calls] == ["write_deliverable", "submit"]
    told = [m.text for m in script.work_requests[1].messages if m.role == "user"]
    assert any("New instruction" in text and "Add the date" in text for text in told)
    assert not any("New instruction" in str(m) for m in script.work_requests[0].messages)


async def test_finishing_early_skips_the_repairs(engine: Engine, script: Script) -> None:
    numbers = count()
    script.triage = substantial()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, f"{GOOD} TODO: more.", "Bus report.md")
        return use(request, "take_note", text=f"Note {next(numbers)}").delivered(seconds=0.3)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await mid_call(engine, script, 2)
    await engine.tell(job_id, CommandKind.FINISH)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.PARTIAL
    assert not [each for each in script.work_requests if "Correct" in each.last_user]


async def test_an_overtaken_tool_call_is_answered(engine: Engine, script: Script) -> None:
    """Providers refuse a conversation in which a call has no result."""
    script.triage = substantial()

    def work(request):
        if "Stop that" in str(request.messages):
            return writes_then_submits(filename="Bus report.md")(request)
        return use(
            request, "delegate", assignments=[{"title": "Depots", "task": "Find the depots."}]
        )

    script.work = work
    script.assistant = lambda request: submits(request).delivered(seconds=SLOW)
    engine.start()
    job_id = await engine.add_job()

    async def assistant_at_work() -> bool:
        return any("one assignment" in each.system for each in script.seen)

    await engine.until(assistant_at_work)
    await engine.tell(job_id, CommandKind.STEER, "Stop that", timing=CommandTiming.NOW)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    messages = await engine.rows(MessageRow, job_id)
    answers = [m.raw["content"] for m in messages if m.role == "tool"]
    assert any("new instruction" in text for text in answers)


async def test_an_approval_and_back(engine: Engine, script: Script, mail: MailServer) -> None:
    def work(request):
        if not request.results("propose_email"):
            return use(
                request,
                "propose_email",
                to=["ann@example.com"],
                subject="Buses",
                body="104 are electric.",
                reason="Ann asked for the number.",
            )
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "approval"
    assert not mail.messages
    (action,) = await engine.services.actions.of_job(job_id)
    yes = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await engine.services.actions.decide(action.id, yes, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert [m["Subject"] for m in mail.messages] == ["Buses"]
    (action,) = await engine.services.actions.of_job(job_id)
    assert action.status == ActionStatus.CONFIRMED
    assert "is confirmed" in str(script.work_requests[-1].messages)


async def test_a_declined_approval_is_not_carried_out(
    engine: Engine, script: Script, mail: MailServer
) -> None:
    def work(request):
        if not request.results("propose_email"):
            return use(
                request, "propose_email", to=["ann@example.com"], subject="Buses", body="Hello"
            )
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    (action,) = await engine.services.actions.of_job(job_id)
    no = ActionDecision(approve=False, fingerprint=action.fingerprint, guidance="Ann knows.")
    await engine.services.actions.decide(action.id, no, engine.owner)
    await engine.until_done(job_id)
    assert not mail.messages
    assert "Ann knows." in str(script.work_requests[-1].messages)


@pytest.mark.parametrize("kind", [CommandKind.CANCEL, CommandKind.PAUSE])
async def test_stopping_a_job_that_waits(engine: Engine, script: Script, kind) -> None:
    script.work = lambda request: use(
        request, "open_point", question="Which one?", why="It matters", changes="result"
    )
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    await engine.tell(job_id, kind)
    wanted = JobStatus.CANCELLED if kind == CommandKind.CANCEL else JobStatus.PAUSED
    await engine.until_status(job_id, wanted)
