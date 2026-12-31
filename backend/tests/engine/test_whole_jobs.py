"""Jobs from the request to the outcome, as a person would see them."""

from decimal import Decimal

from dobby.contract import (
    CommandKind,
    JobMode,
    JobStatus,
    Limits,
    Phase,
    StandingWrite,
    Trigger,
    TriggerKind,
)
from dobby.engine.silence import _may_be_translated
from dobby.store.tables import ClauseRow, SourceRow
from tests.support.rows import job_file

from .harness import Engine
from .script import Reply, Script, is_closing, submits, use, writes

GOOD = "Velmora runs 104 electric buses in passenger service."


def writes_then_submits(text: str = GOOD, filename: str = "answer.md"):
    def work(request):
        if request.results("write_deliverable"):
            return submits(request)
        return writes(request, text, filename)

    return work


def substantial(**changes) -> dict:
    return {
        "mode": "substantial",
        "title": "Electric buses in Velmora",
        "purpose": "Decide on the next order",
        "audience": "The transport committee",
        "deliverables": [{"kind": "document", "title": "Bus report"}],
        "clauses": [
            {
                "text": "State how many buses are electric",
                "words": "How many buses are electric",
                "how_checked": "Look for the number.",
            }
        ],
        "limits": [],
        "open_points": [],
    } | changes


def point(question: str, assumption: str = "", changes: str = "result", **more) -> dict:
    """Something that triage finds open."""
    return {
        "question": question,
        "assumption": assumption,
        "why": "The numbers differ.",
        "changes": changes,
        "options": [],
    } | more


async def test_a_direct_answer(engine: Engine, script: Script) -> None:
    script.work = writes_then_submits()
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert await engine.text(job_id) == GOOD
    job = await engine.job(job_id)
    assert (job.mode, job.phase, job.lease_owner) == (JobMode.DIRECT, Phase.DONE, None)


async def test_a_run_of_standing_work_keeps_the_name_of_that_work(
    engine: Engine, script: Script
) -> None:
    script.work = writes_then_submits()
    trigger = Trigger(kind=TriggerKind.WEBHOOK)
    write = StandingWrite(title="Buses, weekly", request="How many buses?", trigger=trigger)
    work = await engine.services.standing.add(write, engine.owner)
    job_id = await engine.add_job("Buses, weekly", standing_id=work.id)
    engine.start()
    await engine.until_done(job_id)
    assert (await engine.job(job_id)).title == "Buses, weekly"


async def test_a_run_of_standing_work_is_shown_what_the_last_run_delivered(
    engine: Engine, script: Script
) -> None:
    script.work = writes_then_submits()
    trigger = Trigger(kind=TriggerKind.WEBHOOK)
    write = StandingWrite(title="Buses, weekly", request="How many buses?", trigger=trigger)
    work = await engine.services.standing.add(write, engine.owner)
    engine.start()
    first = await engine.add_job("Buses, weekly", standing_id=work.id)
    await engine.until_done(first)
    assert "last run" not in script.work_requests[0].messages[1].text
    engine.clock.advance(7 * 86_400)
    seen = len(script.work_requests)
    script.work = writes_then_submits("Velmora now runs 110 electric buses in passenger service.")
    second = await engine.add_job("Buses, weekly", standing_id=work.id)
    await engine.until_done(second)
    shown = script.work_requests[seen].messages[1].text
    assert "The last run of this standing work ended complete on 30 December 2026." in shown
    assert f'<outside from="the last run\'s answer.md">\n{GOOD}\n</outside>' in shown
    other = await engine.add_job()  # a job of its own has no earlier run
    await engine.until_done(other)
    assert "last run" not in script.work_requests[-1].messages[1].text


async def test_an_answer_in_plain_text_is_kept_and_checked(engine: Engine, script: Script) -> None:
    script.work = lambda _: Reply(text=GOOD)
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert await engine.text(job_id) == GOOD


async def test_an_answer_in_plain_text_is_corrected_in_plain_text(
    engine: Engine, script: Script
) -> None:
    """It used to be taken for talk, and a round of repairs went by with nothing repaired."""
    faulty = f"{GOOD.strip()} [TODO: say where this is from]"
    said = iter([faulty])
    script.work = lambda _: Reply(text=next(said, GOOD))
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert await engine.text(job_id) == GOOD
    assert (await engine.job(job_id)).repairs == 1
    assert len(script.work_requests) == 2, "nobody had to remind it"


async def test_an_answer_that_is_corrected_in_another_language_is_kept(
    engine: Engine, script: Script
) -> None:
    """Hardly a word of it stood in the first one. It is taken once the agent stays with it."""
    english = (
        "Velmora runs 104 electric buses in passenger service. The depot at Harrow Lane holds 16 "
        "of them, and the other 88 stand in the old tram shed beside the river. "
    ) * 2 + "[TODO: say where this is from]"
    german = (
        "In Velmora fahren 104 Elektrobusse im Linienverkehr. Im Betriebshof Harrow Lane stehen 16 "
        "davon, die anderen 88 in der alten Wagenhalle am Fluss. "
    ) * 2
    said = iter([english])
    script.work = lambda _: Reply(text=next(said, german))
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    assert (await engine.text(job_id)).strip() == german.strip()


async def test_talk_about_an_answer_in_plain_text_does_not_replace_it(
    engine: Engine, script: Script
) -> None:
    """A person would get the remark as the answer."""
    faulty = f"{GOOD.strip()} [TODO: say where this is from]"
    talk = "I have looked at it once more, and everything you asked for is there as it should be. "
    said = iter([faulty])
    script.work = lambda _: Reply(text=next(said, talk * 3))
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.PARTIAL
    assert await engine.text(job_id) == faulty


def test_talk_with_the_figures_of_an_answer_is_no_translation() -> None:
    answer = (
        "Velmora runs 104 electric buses in passenger service. The depot at Harrow Lane holds 16 "
        "of them, and the other 88 stand in the old tram shed beside the river. This is what the "
        "city said in its report of May."
    )
    talk = (
        "I have checked the answer again and it is right as it stands: the 104 buses, the 16 at "
        "the depot and the 88 in the shed are all in the report that you gave me. There is nothing "
        "that I would change in it."
    )
    german = (
        "In Velmora fahren 104 Elektrobusse im Linienverkehr. Im Betriebshof Harrow Lane stehen 16 "
        "davon, die anderen 88 in der alten Wagenhalle am Fluss. So steht es im Bericht der "
        "Stadt vom Mai, und seitdem hat sich nichts geändert."
    )
    assert not _may_be_translated(answer, talk)
    assert _may_be_translated(answer, german)


async def test_talk_about_an_answer_that_was_written_does_not_replace_it(
    engine: Engine, script: Script
) -> None:
    faulty = f"{GOOD.strip()} [TODO: say where this is from]"
    talk = "I have corrected the answer as you asked, and it now says where the figure is from. "

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, faulty)
        return submits(request) if len(script.work_requests) < 3 else Reply(text=talk * 3)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.PARTIAL
    assert await engine.text(job_id) == faulty


def researches(request):
    if not (found := request.results("search_web")):
        return use(request, "search_web", query="Velmora electric buses in service")
    if not (opened := request.results("open_page")):
        url = next(word for word in found[0].text.split() if "/audit" in word)
        return use(request, "open_page", url=url)
    if not (cited := request.results("cite")):
        assert "104" in opened[0].text
        words = "there were 104 electric buses in passenger service"
        return use(
            request,
            "cite",
            statement="104 electric buses are in service.",
            kind="finding",
            quotes=[{"source": 1, "quote": words}],
        )
    if not request.results("write_deliverable"):
        assert "[^c1]" in cited[0].text
        text = "# Buses\n\n104 electric buses are in service.[^c1]"
        return writes(request, text, "bus-report.md")
    return submits(request)


async def test_a_paper_with_sources_and_citations(engine: Engine, script: Script) -> None:
    script.triage = substantial()

    script.work = researches
    engine.start()
    job_id = await engine.add_job("Write a report on electric buses in Velmora")
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    sources = await engine.rows(SourceRow, job_id)
    claims = await engine.services.evidences.of_job(job_id)
    assert [each.number for each in sources] == [1]
    assert claims[0].evidence[0].source_id == sources[0].id
    shown = [m.text for m in script.work_requests[-1].messages if m.role == "tool"]
    assert any("<outside from=" in text for text in shown), "pages must be marked as outside words"


async def test_a_question_without_a_guess_stops_only_the_end(
    engine: Engine, script: Script
) -> None:
    """What does not depend on it is done first. The job rests when nothing else is left."""
    script.triage = substantial(open_points=[point("Which year?", options=["2025", "2026"])])

    def work(request):
        told = "\n".join(m.text for m in request.messages)
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "bus-report.md")
        if "answered your question" in told and len(request.results("write_deliverable")) == 1:
            return writes(request, f"{GOOD} That was in 2026.", "bus-report.md")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "question"
    [report] = await engine.services.deliverables.of_job(job_id)
    assert report.current_version == 1, "what could be done was done"
    assert "without it" in script.work_requests[0].told
    (question,) = await engine.questions(job_id)
    assert question.asked
    assert question.clause_id is None
    await engine.services.briefs.answer(job_id, question.id, "2026", engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert "2026" in await engine.text(job_id, "Bus report.md")


async def test_a_question_that_does_not_block(engine: Engine, script: Script) -> None:
    """The work goes on with the assumption, and the agent hears what the answer changes."""

    def work(request):
        if not request.results("open_point"):
            return use(
                request,
                "open_point",
                question="Does this include leased buses?",
                why="It changes the total",
                assumption="Leased buses are included.",
                changes="result",
            )
        if not request.results("write_deliverable"):
            return writes(request, GOOD)
        if "Only owned ones" not in str(request.messages):
            return use(request, "take_note", text=f"Still working {len(request.messages)}")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    (question,) = await engine.until(lambda: engine.questions(job_id))
    await engine.services.briefs.answer(job_id, question.id, "Only owned ones", engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    told = next(
        m.text for m in script.work_requests[-1].messages if "answered your question" in m.text
    )
    assert "Leased buses are included." in told


async def test_a_failed_check_is_repaired(engine: Engine, script: Script) -> None:
    def work(request):
        wrote = request.results("write_deliverable")
        if not wrote:
            return writes(request, f"{GOOD} TODO: add the date.")
        if "Nothing left unfinished" in str(request.messages) and len(wrote) == 1:
            return writes(request, GOOD)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert (await engine.job(job_id)).repairs == 1
    assert await engine.text(job_id) == GOOD


async def test_repairs_end_and_the_gap_is_reported(engine: Engine, script: Script) -> None:
    script.work = writes_then_submits(f"{GOOD} TODO: add the date.")
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.PARTIAL
    assert (await engine.job(job_id)).repairs == 2


async def test_claiming_to_be_done_does_not_complete_a_job(engine: Engine, script: Script) -> None:
    """Without a result there is nothing to check, whatever the agent says about it."""
    script.triage = substantial()
    script.work = lambda _: Reply(text="Everything is done and verified.")
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status != JobStatus.COMPLETE


async def test_a_used_up_budget_asks_and_goes_on_when_raised(
    engine: Engine, script: Script
) -> None:
    script.triage = substantial()
    script.work = lambda request: use(
        request, "take_note", text=f"Note {len(request.results('take_note'))}"
    )
    engine.start()
    job_id = await engine.add_job(limits={"budget_usd": "0.10"})
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "limit"
    assert (await engine.services.budget.summary(job_id)).spent_usd <= Decimal("0.10")
    script.work = writes_then_submits(filename="bus-report.md")
    await engine.services.terms.change_limits(job_id, Limits(budget_usd=Decimal(3)), engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_finishing_with_what_there_is_when_the_budget_is_used_up(
    engine: Engine, script: Script
) -> None:
    script.triage = substantial()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "bus-report.md")
        return use(request, "take_note", text=f"Note {len(request.results('take_note'))}")

    script.work = work
    engine.start()
    job_id = await engine.add_job(limits={"budget_usd": "0.10"})
    await engine.until_status(job_id, JobStatus.WAITING)
    await engine.tell(job_id, CommandKind.FINISH)
    outcome = await engine.until_done(job_id)
    assert outcome.status in (JobStatus.COMPLETE, JobStatus.PARTIAL)
    assert await engine.text(job_id, "Bus report.md") == GOOD


async def test_going_round_in_circles_ends(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = lambda r: submits(r) if is_closing(r) else use(r, "list_files")
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status not in (JobStatus.COMPLETE, JobStatus.CANCELLED)
    levels = [each.data["level"] for each in await engine.events(job_id, "stall.entered")]
    assert levels == ["nudge", "change_approach", "fresh_context", "stop"]
    assert (await engine.job(job_id)).step < 25


async def test_saying_the_same_again_is_no_progress(engine: Engine, script: Script) -> None:
    """With a model that costs nothing, a job that only reported its progress went on for ever."""
    script.triage = substantial()
    same = "Still working on it."
    script.work = lambda r: submits(r) if is_closing(r) else use(r, "record_progress", text=same)
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    assert (await engine.job(job_id)).step < 25


async def test_the_agent_is_told_what_was_attached(engine: Engine, script: Script) -> None:
    """Requests such as "summarise this" do not say that there is a file, or what it is called."""
    file = await engine.services.files.intake("lease.txt", b"The rent is 900 euros.")
    script.work = writes_then_submits()
    job_id = await engine.add_job("Summarise this.")
    async with engine.services.database.session() as session:
        session.add(job_file(job_id, file.id, file.name))
    engine.start()
    await engine.until_done(job_id)
    first = script.work_requests[0].told
    assert "A lease.txt, facts, 1 line." in first
    assert "read_file opens each by its letter. Programs find them in supplied/." in first


async def test_a_revision_after_the_job_was_done(engine: Engine, script: Script) -> None:
    def work(request):
        wanted = GOOD if "say it in full" not in str(request.messages) else f"{GOOD} In full."
        if any(each.arguments.get("text") == wanted for each in request.results()):
            return submits(request)
        return writes(request, wanted)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    await engine.tell(job_id, CommandKind.REVISE, "Please say it in full")

    async def second_round():
        job = await engine.job(job_id)
        return job.round == 2 and job.status == JobStatus.COMPLETE

    await engine.until(second_round, "the second round")
    assert await engine.text(job_id) == f"{GOOD} In full."
    assert (await engine.outcome(job_id)).status == JobStatus.COMPLETE


async def test_assistants_report_to_the_lead(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    tasks = [
        {"title": title, "task": f"Find out about {title}, for 2026, with sources."}
        for title in ("depots", "costs")
    ]

    def work(request):
        if not (reports := request.results("delegate")):
            return use(request, "delegate", assignments=tasks)
        assert "About depots" in reports[0].text
        assert "About costs" in reports[0].text
        return writes_then_submits(filename="bus-report.md")(request)

    def assistant(request):
        assert not request.offers("write_deliverable", "open_point", "delegate")
        title = "depots" if "about depots" in str(request.messages) else "costs"
        return use(request, "submit", report=f"About {title}: enough.")

    script.work, script.assistant = work, assistant
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    ended = await engine.events(job_id, "strand.finished")
    assert sorted(each.data["title"] for each in ended if "title" in each.data) == [
        "costs",
        "depots",
    ]


async def test_a_greeting_in_a_request_is_no_line_of_the_brief(
    engine: Engine, script: Script
) -> None:
    request = "Hi! How many buses are electric? Thank you!"
    wishes = substantial()["clauses"]
    polite = [{"text": each, "words": each, "how_checked": ""} for each in ("Hi!", "Thank you!")]
    script.triage = substantial(clauses=[polite[0], *wishes, polite[1]])
    script.work = writes_then_submits(filename="Bus report.md")
    engine.start()
    job_id = await engine.add_job(request)
    await engine.until_done(job_id)
    assert [each.text for each in await engine.rows(ClauseRow, job_id)] == [wishes[0]["text"]]
