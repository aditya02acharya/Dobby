"""Things that happen at a moment nobody would choose. Each of these once went wrong."""

import asyncio
import time
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.request import ToolCall

from dobby.contract import (
    ActionDecision,
    ActionStatus,
    ClauseEdit,
    CommandKind,
    CommandTiming,
    JobStatus,
    Limits,
    Phase,
)
from dobby.engine import drafting, team
from dobby.engine import triage as triage_phase
from dobby.engine.kit import MAX_REPAIRS
from dobby.store.tables import (
    ClauseRow,
    CommandRow,
    DecisionRow,
    OutcomeRow,
    StrandRow,
    ToolCallRow,
)
from tests.support.smtp import MailServer

from .harness import MODEL, Engine
from .script import Reply, Script, call, is_met, submits, use, writes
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
    assert names == ["Report.md"]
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
        if len(request.results("write_deliverable")) == 1:
            return writes(request, "104 bus électriques.")
        return submits(request)

    script.work = work
    script.assistant = lambda request: submits(request).delivered(seconds=2)
    engine.start()
    job_id = await engine.add_job()

    async def assistant_at_work() -> bool:
        return any("one assignment" in each.system for each in script.seen)

    await engine.until(assistant_at_work)
    async with engine.services.database.session() as session:  # both before the worker looks
        for kind in (CommandKind.PAUSE, CommandKind.STEER):
            await asyncio.sleep(0.001)
            session.add(
                CommandRow(
                    job_id=job_id,
                    kind=kind,
                    text="In French" if kind == CommandKind.STEER else "",
                    timing=CommandTiming.NOW,
                    by="Owner",
                    at=engine.clock.now(),
                )
            )
        data = {"command_id": "", "kind": kind}
        await engine.services.events.append(session, job_id, "command.received", data)
    await engine.until_status(job_id, JobStatus.PAUSED)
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

    script._respond = slow_triage
    engine.start()
    job_id = await engine.add_job()

    async def reading() -> bool:
        return bool(seen)

    await engine.until(reading)
    await engine.tell(job_id, CommandKind.STEER, "Only trams", timing=CommandTiming.NOW)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert "Only trams" in seen[-1]


async def test_finishing_a_paused_job_drops_what_it_was_about_to_do(
    engine: Engine, script: Script
) -> None:
    """Otherwise the calls would be made after a revision, long after anybody wanted them."""

    def work(request):
        if "Shorter" in str(request.messages):
            made = sum(len(message.tool_calls) for message in request.messages)
            assert len(request.results()) == made, "every call needs a result"
            return submits(request) if len(script.work_requests) > 2 else writes(request, "104.")
        calls = use(request, "delegate", assignments=[{"title": "All", "task": "Find it all."}])
        return Reply(calls=(*calls.calls, *writes(request, GOOD).calls))

    script.work = work
    script.assistant = lambda request: submits(request).delivered(seconds=5)
    engine.start()
    job_id = await engine.add_job()

    async def assistant_at_work() -> bool:
        return any("one assignment" in each.system for each in script.seen)

    await engine.until(assistant_at_work)
    await engine.tell(job_id, CommandKind.PAUSE)
    await engine.until_status(job_id, JobStatus.PAUSED)
    await engine.tell(job_id, CommandKind.FINISH)
    await engine.until_done(job_id)
    await engine.tell(job_id, CommandKind.REVISE, "Shorter")

    async def revised() -> bool:
        return len(await engine.rows(OutcomeRow, job_id)) == 2

    await engine.until(revised)
    calls = await engine.rows(ToolCallRow, job_id)
    states = [each.state for each in sorted(calls, key=lambda call: call.id)]
    assert states[:3] == ["cancelled", "cancelled", "done"], [(c.tool, c.state) for c in calls]


async def test_the_deadline_ends_a_step_under_way(engine: Engine, script: Script) -> None:
    script.triage = substantial()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "bus-report.md")
        return submits(request).delivered(seconds=20)

    script.work = work
    deadline = engine.clock.now() + timedelta(hours=1)
    job_id = await engine.add_job(limits={"deadline_at": deadline.isoformat()})
    engine.start()

    async def asked_again() -> bool:
        return len(script.work_requests) == 2

    await engine.until(asked_again)
    engine.clock.advance(3_601)
    began = time.monotonic()
    outcome = await engine.until_done(job_id)
    assert time.monotonic() - began < 15
    assert outcome.status == JobStatus.COMPLETE, outcome


async def test_assistants_keep_to_the_working_time(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    asked = []

    def assistant(request):
        asked.append(request)
        engine.clock.advance(300)
        return use(request, "take_note", text=f"Note {len(asked)}")

    script.assistant = assistant
    assignment = {"title": "Depots", "task": "Find the depots."}
    script.work = lambda request: use(request, "delegate", assignments=[assignment])
    engine.start()
    job_id = await engine.add_job(limits={"working_minutes": 25})
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "limit"
    assert len(asked) <= 6


async def test_an_assistant_that_breaks_does_not_stop_the_others(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = team.ask

    async def breaks_for_one(hold, agent, purpose):
        if agent.strand.title == "Broken":
            raise ZeroDivisionError
        return await original(hold, agent, purpose)

    monkeypatch.setattr(team, "ask", breaks_for_one)

    def work(request):
        if not (reports := request.results("delegate")):
            assignments = [
                {"title": "Broken", "task": "Find the depots."},
                {"title": "Whole", "task": "Find the depots."},
            ]
            return use(request, "delegate", assignments=assignments)
        assert "16 at Harrow Lane" in reports[0].text
        assert "stopped before it could report" in reports[0].text
        return writes_then_submits()(request)

    script.work = work
    script.assistant = lambda request: use(request, "submit", report="16 at Harrow Lane")
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    strands = {each.title: each.status for each in await engine.rows(StrandRow, job_id)}
    assert (strands["Broken"], strands["Whole"]) == ("failed", "done")


async def test_an_assistant_that_says_what_it_will_do_is_reminded(
    engine: Engine, script: Script
) -> None:
    def work(request):
        if not (reports := request.results("delegate")):
            assignment = {"title": "Depots", "task": "Find the depots."}
            return use(request, "delegate", assignments=[assignment])
        assert "16 at Harrow Lane" in reports[0].text
        return writes_then_submits()(request)

    def assistant(request):
        if "without a tool call" in str(request.messages):
            return use(request, "submit", report="16 at Harrow Lane")
        return Reply(text="Let me look for the depots.")

    script.work, script.assistant = work, assistant
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_another_model_also_goes_to_the_assistants(engine: Engine, script: Script) -> None:
    """One that waits because its model is gone must not go on waiting for it."""
    assignment = {"title": "Depots", "task": "Find the depots."}

    def work(request):
        if not request.results("delegate"):
            return use(request, "delegate", assignments=[assignment])
        return writes_then_submits()(request)

    def assistant(request):
        if request.model != MODEL:
            raise GatewayError(404, "No such model")
        return submits(request)

    script.work, script.assistant = work, assistant
    engine.start()
    job_id = await engine.add_job(model=f"{engine.gateway_id}/mock/responses")
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "model"
    other = f"{engine.gateway_id}/{MODEL}"
    await engine.services.terms.change_model(job_id, other, None, engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_what_a_failed_call_said_is_read_before_the_work_is_handed_in(
    engine: Engine, script: Script
) -> None:
    """A model may write and submit in one turn. Then it has not seen whether writing worked."""

    def work(request):
        if not request.results():
            wrong = ToolCall("write_deliverable", '{"filename": "answer.md"}')
            return Reply(calls=(wrong, call(request, "submit")))
        if len(request.results("write_deliverable")) == 1:
            return writes(request, GOOD)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert (await engine.job(job_id)).repairs == 0


async def test_an_outage_while_checking_is_waited_out(engine: Engine, script: Script) -> None:
    """A review that nobody could make says nothing about the work, so it is tried again first."""

    def down(request):
        raise GatewayError(529, "Overloaded")

    script.triage, script.review = substantial(), down
    script.work = writes_then_submits(filename="Bus report.md")
    engine.start()
    job_id = await engine.add_job()

    async def waits() -> bool:
        return (await engine.job(job_id)).wake_at is not None

    await engine.until(waits)
    job = await engine.job(job_id)
    assert (job.phase, job.outages) == (Phase.CHECK, 1)
    assert "Trying again" in job.activity
    script.review = is_met
    engine.clock.advance(60)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_a_brief_that_changes_during_the_last_checks_is_worked_on(
    engine: Engine, script: Script
) -> None:
    """The agent has used up its repairs, but this is new work and not a repair."""
    changed = asyncio.Event()

    def work(request):
        if "New line" in str(request.messages) and len(request.results("write_deliverable")) < 2:
            return writes(request, f"{GOOD}\n\nHarrow Lane has 16 buses.", "Bus report.md")
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "Bus report.md")
        return submits(request)

    def review(request):
        reply = is_met(request)
        return reply if changed.is_set() else reply.delivered(seconds=2)

    script.triage, script.work, script.review = substantial(), work, review
    engine.start()
    job_id = await engine.add_job(repairs=MAX_REPAIRS)

    async def checking() -> bool:
        return (await engine.job(job_id)).phase == Phase.CHECK

    await engine.until(checking)
    line = ClauseEdit(text="Name the depot with most buses")
    await engine.services.briefs.add(job_id, line, engine.owner)
    changed.set()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert "Harrow Lane" in await engine.text(job_id, "Bus report.md")


async def test_a_brief_that_changes_during_a_repair_is_met_and_checked_again(
    engine: Engine, script: Script
) -> None:
    """The line whose check had passed is a different one now, so that check counts for nothing."""
    repairing, changed = asyncio.Event(), asyncio.Event()

    def work(request):
        told = str(request.messages)
        written = len(request.results("write_deliverable"))
        if not written:
            return writes(request, f"{GOOD} TODO: say where.", "Bus report.md")
        if "Checks found problems" in told and written == 1:
            repairing.set()
            slowly = 0 if changed.is_set() else 3
            return writes(request, GOOD, "Bus report.md").delivered(seconds=slowly)
        if "is now “Name the depot" in told and written == 2:
            return writes(request, f"{GOOD}\n\nHarrow Lane has 16 buses.", "Bus report.md")
        return submits(request)

    script.triage, script.work = substantial(), work
    engine.start()
    job_id = await engine.add_job()

    async def is_repairing() -> bool:
        return repairing.is_set()

    await engine.until(is_repairing)
    (line,) = await engine.rows(ClauseRow, job_id)
    edit = ClauseEdit(text="Name the depot with most buses")
    await engine.services.briefs.edit(job_id, line.id, edit, engine.owner)
    changed.set()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    assert "Harrow Lane" in await engine.text(job_id, "Bus report.md")
    reviews = [each.last_user for each in script.seen if each.wants("verdict", "quote")]
    assert any("Name the depot" in each and "Harrow Lane" in each for each in reviews)


async def test_half_a_character_in_an_argument_does_no_harm(engine: Engine, script: Script) -> None:
    def work(request):
        if not request.results("take_note"):
            return use(request, "take_note", text="Buses \ud83d")
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_a_long_text_is_not_read_again_for_every_line(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = drafting.from_json
    sizes = []

    def counted(arguments: str, **options: Any) -> Any:
        sizes.append(len(arguments))
        return read(arguments, **options)

    monkeypatch.setattr(drafting, "from_json", counted)
    text = f"{GOOD}\n\n" * 2_000
    script.work = writes_then_submits(text)
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    assert sizes, "it was not shown at all"
    assert sum(sizes) < 60 * len(text)


async def test_a_model_that_asks_too_much_is_held_to_two_questions(
    engine: Engine, script: Script
) -> None:
    asked = [
        {"text": f"Question {n}?", "why": "", "options": [], "blocking": n == 9, "assumption": "x"}
        for n in range(10)
    ]
    script.triage = substantial(questions=asked)
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    kept = {each.text for each in await engine.questions(job_id)}
    assert kept == {"Question 9?", "Question 0?"}


async def test_what_the_request_says_about_money_holds(engine: Engine, script: Script) -> None:
    stated = {"field": "budget_usd", "value": "1", "words": "spend at most $1"}
    script.triage = substantial(limits=[stated])
    script.work = writes_then_submits()
    engine.start()
    job_id = await engine.add_job("How many buses are electric? But spend at most $1.")
    await engine.until_done(job_id)
    assert (await engine.services.policy.effective(job_id)).budget_usd == Decimal(1)


async def test_an_amount_set_after_the_request_replaces_what_the_request_says(
    engine: Engine, script: Script
) -> None:
    stated = {"field": "budget_usd", "value": "1", "words": "spend at most $1"}
    script.triage = substantial(limits=[stated])
    script.work = writes_then_submits()
    job_id = await engine.add_job("How many buses are electric? But spend at most $1.")
    later = Limits(budget_usd=Decimal(3))
    await engine.services.terms.change_limits(job_id, later, engine.owner)
    engine.start()  # nobody had read the request yet
    await engine.until_done(job_id)
    assert (await engine.services.policy.effective(job_id)).budget_usd == Decimal(3)
    decisions = [each.text for each in await engine.rows(DecisionRow, job_id)]
    assert "The request's limit “spend at most $1” does not apply." in decisions
