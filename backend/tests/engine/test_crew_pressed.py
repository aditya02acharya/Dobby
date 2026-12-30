"""Assistants in a bad moment: no time left, long reports, a model that is gone, many words."""

import asyncio
from types import SimpleNamespace

import pytest

from dobby.contract import CommandKind, CommandTiming, EndedBy, JobStatus, Limits, ModelEdit
from dobby.engine import assistant as assistants
from dobby.engine import crew as crews
from dobby.engine.crew import Crew
from dobby.store.tables import MessageRow, QuestionRow, StrandRow
from tests.support.web import Site

from .delegation import (
    FIGURES,
    REPORT,
    TOPICS,
    Assistants,
    asked_by,
    assignments,
    pages,
    patient_lead,
    until_asked,
    write_up,
)
from .harness import MODEL, Engine
from .script import Script, is_closing, submits, use
from .test_closing import closes
from .test_crew import all_right, only_talks, strand
from .test_whole_jobs import substantial


@pytest.fixture
def world(site: Site, script: Script) -> Assistants:
    pages(site)
    script.triage = substantial()
    script.work = lambda request: closes(request) if is_closing(request) else patient_lead(request)
    script.assistant = crew = Assistants(site)
    return crew


async def test_nobody_turns_in_circles_when_the_time_is_used_up(
    engine: Engine, script: Script, world: Assistants, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lead is still answering, so nobody can ask for more time yet."""
    looks = []
    is_up = assistants._time_is_up
    monkeypatch.setattr(assistants, "_time_is_up", lambda *of: looks.append(1) or is_up(*of))
    world.notes, world.seconds = 9, 0.3

    def lead(request):
        if request.results("delegate") and not request.results("take_note"):
            return use(request, "take_note", text="Hm.").delivered(seconds=4)
        return patient_lead(request)

    script.work = lead
    engine.start()
    job_id = await engine.add_job(limits={"working_minutes": 10})
    await until_asked(engine, script, 3)
    await engine.tell(job_id, CommandKind.STEER, "Only 2025.")

    async def lead_thinks() -> bool:
        return any(each.results("delegate") for each in script.work_requests)

    await engine.until(lead_thinks)
    engine.clock.advance(11 * 60)
    before = len(looks)
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "limit"
    assert len(looks) - before <= 6, "each of the three looks at the time once or twice"
    more = Limits(working_minutes=60)
    await engine.services.terms.change_limits(job_id, more, engine.owner)
    await all_right(engine, job_id)


async def test_a_pause_and_a_stopped_worker_keep_what_each_has(
    engine: Engine, script: Script, world: Assistants
) -> None:
    world.notes, world.seconds = 5, 0.4
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3)
    await engine.tell(job_id, CommandKind.PAUSE)
    await engine.until_status(job_id, JobStatus.PAUSED)
    birch = await strand(engine, job_id, "Birch")
    await engine.tell(job_id, CommandKind.STEER, "It is Birch Town.", strand_id=birch.id)
    asked = len(script.seen)
    await asyncio.sleep(1)
    assert len(script.seen) == asked, "nobody goes on in secret"
    await engine.tell(job_id, CommandKind.RESUME)
    await until_asked(engine, script, 2, "take_note")
    await engine.stop()  # as when Dobby is updated
    engine.start()
    await all_right(engine, job_id)
    assert (await strand(engine, job_id, "Birch")).result == "Birch Town runs 52 electric buses."


async def test_long_reports_told_by_the_engine_all_reach_the_lead(
    engine: Engine, script: Script, world: Assistants
) -> None:
    ref = f"{engine.gateway_id}/{MODEL}"
    await engine.services.models.edit(ref, ModelEdit(context_tokens=32_000), engine.owner)
    world.notes = 0
    short = world.report
    padding = "The depot at Mill Lane was looked at as well, and it has nothing new. " * 260
    world.report = lambda request: f"{short(request)} {padding} THE END"

    def lead(request):
        said = "\n".join(each.text for each in request.messages if each.role != "assistant")
        there = all(f"runs {FIGURES[name]} electric buses." in said for name in TOPICS)
        if there and not request.results("recall"):
            key, start = said.split("call recall with id str_")[1].split(".]")[0].split(", start ")
            return use(request, "recall", id=f"str_{key}", start=int(start))
        return only_talks(request) if there or not request.results("delegate") else submits(request)

    script.work = lead
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3, "open_page")
    await engine.tell(job_id, CommandKind.STEER, "Only 2025.", timing=CommandTiming.NOW)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    [rest] = script.work_requests[-1].results("recall")
    assert "Mill Lane" in rest.text
    assert "<outside" in rest.text


async def test_an_answer_during_a_call_is_not_yet_taken_into_account(
    engine: Engine, script: Script, world: Assistants
) -> None:
    def work(request):
        if not request.results("open_point"):
            return use(
                request,
                "open_point",
                question="Which ones?",
                assumption="All of them",
                why="A guess",
                changes="result",
            )
        if "Only the red ones" in str(request.messages):
            return write_up(request).delivered(seconds=0.5)
        return use(request, "take_note", text="Hm.").delivered(seconds=2)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def thinks() -> bool:
        return any(each.results("open_point") for each in script.work_requests)

    await engine.until(thinks)
    seen = []

    async def answered() -> QuestionRow:
        [question] = await engine.questions(job_id)
        return question

    question = await answered()
    await engine.services.briefs.answer(job_id, question.id, "Only the red ones", engine.owner)

    async def is_seen() -> bool:
        seen.append((await answered()).seen_at_step)
        return seen[-1] is not None

    await engine.until(is_seen)
    asked = [e for e in script.work_requests if "Only the red ones" in str(e.messages)]
    assert asked, "it counts as seen, and no question to the lead had it"


async def test_a_word_of_the_lead_is_read_by_one_at_its_last_step(
    engine: Engine, script: Script, world: Assistants, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lead was told "Told: Birch", and Birch ended without having read it."""
    monkeypatch.setattr(assistants, "MOST_STEPS", 5)
    text = "It is Birch Town."

    def assistant(request):
        reply = world(request)
        return reply.delivered(seconds=3) if len(request.results()) == 4 else reply

    def lead(request):
        if not request.results("delegate"):
            return use(request, "delegate", assignments=assignments())
        done = len(request.results("direct_assistants"))
        if not done:
            return use(request, "direct_assistants", do="tell", names=["Birch"], text=text)
        if done == 1:
            return use(request, "direct_assistants", do="wait")
        return write_up(request)

    script.work, script.assistant = lead, assistant
    engine.start()
    job_id = await engine.add_job()

    async def at_its_last() -> bool:
        return len(asked_by(script, "Birch")) == 5

    await engine.until(at_its_last)
    await engine.tell(job_id, CommandKind.STEER, "Hurry.")
    await engine.until_done(job_id)
    assert (await strand(engine, job_id, "Birch")).result == "Birch Town runs 52 electric buses."


async def test_finishing_when_the_model_is_not_offered_any_more(
    engine: Engine, script: Script, world: Assistants
) -> None:
    world.notes, world.seconds = 9, 0.3
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3)
    await engine.services.gateways.remove(engine.gateway_id, engine.owner)
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "model"
    await engine.tell(job_id, CommandKind.FINISH)
    outcome = await engine.until_done(job_id)
    assert outcome.ended_by == EndedBy.FINISH
    assert (await engine.text(job_id, REPORT)).count("[^c") == 3


async def test_many_words_at_once_each_arrive_once(
    engine: Engine, script: Script, world: Assistants
) -> None:
    world.notes, world.seconds = 9, 0.3
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3)
    crew = {name: await strand(engine, job_id, name) for name in TOPICS}
    words = [(name, f"{name} word {n:02}") for n in range(5) for name in TOPICS]
    await asyncio.gather(
        *(
            engine.tell(
                job_id,
                CommandKind.STEER,
                text,
                strand_id=crew[name].id,
                timing=CommandTiming.NOW if index % 2 else CommandTiming.AFTER_STEP,
            )
            for index, (name, text) in enumerate(words)
        )
    )
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    messages = [m for m in await engine.rows(MessageRow, job_id) if m.kind == "word"]
    for name, text in words:
        holding = [m.strand_id for m in messages if text in str(m.raw)]
        assert holding == [crew[name].id]
    assert len(await engine.events(job_id, "strand.read")) == len(words)
    assert {e.status for e in await engine.rows(StrandRow, job_id)} == {"done"}


async def test_one_that_starts_while_the_others_are_looked_at_is_left_alone(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    crew = Crew(SimpleNamespace(kit=engine.services, job_id="job"))  # ty: ignore[invalid-argument-type]
    stopped, new = (asyncio.create_task(asyncio.sleep(60)) for _ in range(2))
    crew._tasks["stopped"] = stopped

    async def nobody(*_) -> list[StrandRow]:
        crew._tasks["new"] = new
        return []

    monkeypatch.setattr(crews, "assistants_at_work", nobody)
    await crew.look()
    assert stopped.cancelled()
    assert not new.done()
    new.cancel()
