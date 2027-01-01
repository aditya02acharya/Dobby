"""What becomes of words that a person says after the brief was agreed."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from dobby.contract import (
    ClauseEdit,
    ClauseOrigin,
    CommandEdit,
    CommandKind,
    JobDetail,
    JobMode,
    JobStatus,
    Limits,
    RoundStatus,
)
from dobby.engine.amending import _faithful
from dobby.prompts.schemas import ReadLine
from dobby.sources.said import PUT_TOGETHER

from .harness import Engine
from .script import Reply, Script, answer, is_met, submits, use, writes
from .test_whole_jobs import GOOD, point, substantial, writes_then_submits

FRENCH = "Velmora exploite 104 bus électriques en service voyageurs."
REPORT = "Bus report.md"


def reads(*lines: dict[str, Any], **more: Any):
    usual = {"line": 0, "how_checked": "Look."}
    return lambda request: answer(request, lines=[usual | each for each in lines], **more)


def follows(text: str, marker: str, filename: str = REPORT):
    """Writes the first report, and once it has heard `marker`, the other `text`."""

    def work(request):
        heard = marker in str(request.messages)
        written = len(request.results("write_deliverable"))
        if not written or (heard and written == 1):
            return writes(request, text if heard else GOOD, filename)
        return submits(request)

    return work


async def reported(engine: Engine, script: Script) -> str:
    """Round 1 of a job with a brief of one line."""
    script.triage = substantial()
    script.work = writes_then_submits(filename=REPORT)
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    engine.clock.advance(60)
    return job_id


async def round_two(engine: Engine, job_id: str, text: str, **more: Any) -> JobDetail:
    await engine.tell(job_id, CommandKind.REVISE, text, **more)

    async def ended() -> JobDetail | None:
        detail = await engine.services.jobs.detail(job_id)
        return detail if detail.round == 2 and detail.outcome else None

    return await engine.until(ended, "the second round to end")


async def test_whoever_reads_the_words_is_told_what_was_pointed_at(
    engine: Engine, script: Script
) -> None:
    """ "Call this button Start" asks for nothing that can be checked without the button."""
    job_id = await reported(engine, script)
    asked: list[str] = []

    def reads_it(request: Any) -> Any:
        asked.append(str(request.messages))
        return answer(request, lines=[])

    script.amend = reads_it
    place = {"kind": "element", "words": "the “Check” button", "selector": "#check"}
    await round_two(engine, job_id, "Call this button Start.", places=[place])
    assert "what the page calls “the 'Check' button”, element #check" in asked[0]
    judged = [
        str(each.messages) for each in script.seen if "Later instruction" in str(each.messages)
    ]
    assert judged
    assert all("(about what the page calls “the 'Check' button”" in each for each in judged)


async def test_words_that_change_a_line_stand_beside_it(engine: Engine, script: Script) -> None:
    job_id = await reported(engine, script)
    suggestion = "State in French how many buses are electric"
    script.amend = reads({"words": "Write it in French", "line": 1, "text": suggestion})
    script.work = follows(FRENCH, "in French")
    detail = await round_two(engine, job_id, "Write it in French.")

    [line] = detail.brief.clauses
    assert (line.text, line.origin) == ("State how many buses are electric", ClauseOrigin.READ)
    [later] = line.changed_by
    assert (later.words, later.suggestion) == ("Write it in French", suggestion)
    assert detail.commands[0].lines == [1]
    assert await engine.text(job_id, REPORT) == FRENCH

    edit = ClauseEdit(unchanged_by=later.command_id)
    brief = await engine.services.briefs.edit(job_id, line.id, edit, engine.owner)
    assert brief.clauses[0].changed_by == []


async def test_nobody_is_asked_again_what_they_have_said_since(
    engine: Engine, script: Script
) -> None:
    guess = "Reckons with 104 buses"
    script.triage = substantial(open_points=[point("104 buses or 98?", guess)])
    script.work = follows(f"{GOOD} There are 98.", "98 it is")
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).guesses
    line = next(
        each.number
        for each in (await engine.services.jobs.detail(job_id)).brief.clauses
        if each.text == guess
    )
    script.amend = reads({"words": "98 it is", "line": line, "text": "Reckons with 98 buses"})
    detail = await round_two(engine, job_id, "98 it is.")

    assert detail.questions == []
    assert detail.guesses == []
    assert "104 buses or 98?" not in str(script.work_requests[-1].messages[-3:])

    # Those words were about something else, so the question stands as it did.
    clause = next(each for each in detail.brief.clauses if each.number == line)
    edit = ClauseEdit(unchanged_by=detail.commands[0].id)
    await engine.services.briefs.edit(job_id, clause.id, edit, engine.owner)
    detail = await engine.services.jobs.detail(job_id)
    assert [each.text for each in detail.questions] == ["104 buses or 98?"]


async def test_a_new_requirement_is_a_line_and_is_checked(engine: Engine, script: Script) -> None:
    job_id = await reported(engine, script)
    script.amend = reads(
        {"words": "list the depots", "text": "It lists the depots"},
        {"words": "Never name a driver", "text": "It names a driver"},  # what a bad reader makes
        {"words": "drop line 1", "text": "Line 1 is dropped"},  # which nobody said
    )
    script.work = follows(f"{GOOD} Depots: North and South.", "depots")
    detail = await round_two(engine, job_id, "Also list the depots. Never name a driver.")

    texts = [(each.number, each.text, each.origin, each.round) for each in detail.brief.clauses]
    assert texts[1:] == [
        (2, "It lists the depots", ClauseOrigin.READ, 2),
        (3, "Never name a driver", ClauseOrigin.READ, 2),
    ]
    assert detail.brief.clauses[0].active
    assert detail.guesses == [], "words of a person are never called an assumption"
    judged = {each.clause_id for each in detail.checks if each.clause_id}
    assert judged == {each.id for each in detail.brief.clauses}
    assert detail.status == JobStatus.COMPLETE


async def test_words_that_begin_as_go_on_does_are_read_too(engine: Engine, script: Script) -> None:
    job_id = await reported(engine, script)
    script.amend = reads({"words": "list the depots", "text": "It lists the depots"})
    script.work = follows(f"{GOOD} Depots: North and South.", "depots")
    detail = await round_two(engine, job_id, f"{PUT_TOGETHER} Also list the depots.")
    assert [each.text for each in detail.brief.clauses][1:] == ["It lists the depots"]
    assert not detail.commands[-1].put_together


async def test_a_not_that_stands_before_the_words_is_not_lost(
    engine: Engine, script: Script
) -> None:
    job_id = await reported(engine, script)
    script.amend = reads({"words": "name the drivers", "text": "It names the drivers"})
    script.work = follows(GOOD + " No names.", "drivers")
    detail = await round_two(engine, job_id, "Do not name the drivers.")
    assert len(detail.brief.clauses) == 1


@pytest.mark.parametrize(
    ("words", "text", "stays"),
    [
        # A denial from the sentence beside it, and "nothing else" for "just".
        ("The names of drivers stay out", "It does not contain the names of drivers", True),
        ("Just the number", "It gives the number and nothing else", True),
        ("add a table of the costs", "It has no table of the costs", False),
        ("add 5 pictures", "It has pictures", False),
        ("Drop the prices", "It has no prices", True),
        ("Compare the two towns", "It compares the two towns and no names of drivers", True),
        # The opposite of what was said.
        ("Use only the figures of 2026", "It does not use the figures of 2026", False),
        ("Just send the number", "The number is not sent", False),
        ("Drop the prices", "It must not drop the prices", False),
        ("Print the names of streets", "Never print the names of streets", False),
    ],
)
def test_a_sentence_of_the_model_stands_while_it_says_what_was_said(
    words: str, text: str, stays: bool
) -> None:
    said = f"{words}. Never print the names of drivers in it."
    wanted = ReadLine(words=words, text=text, how_checked="Look.")
    assert (_faithful(wanted, words, said) == text) is stays


async def test_a_short_answer_that_grows_gets_a_brief_and_its_files_first(
    engine: Engine, script: Script
) -> None:
    script.work = writes_then_submits()
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    engine.clock.advance(60)
    asked_before = len(script.work_requests)
    script.amend = reads(
        {"words": "a report", "text": "It is a report"},
        substantial=True,
        deliverables=[
            {"kind": "document", "title": "Bus report"},
            {"kind": "spreadsheet", "title": "Bus figures"},
        ],
    )

    def work(request) -> Reply:
        if not request.results("write_deliverable") or GOOD in str(request.messages[-1]):
            return writes(request, f"# Report\n\n{GOOD}", REPORT)
        return submits(request)

    script.work = work
    await engine.tell(job_id, CommandKind.REVISE, "Make it a report, with a spreadsheet.")

    async def asked() -> bool:
        return len(script.work_requests) > asked_before

    await engine.until(asked, "the lead to be asked again")
    first = script.work_requests[asked_before]
    shown = f"{first.system}\n{first.messages}"
    assert "It is a report" in shown
    assert "Bus figures" in shown
    job = await engine.job(job_id)
    assert job.mode == JobMode.SUBSTANTIAL


async def test_a_limit_in_an_instruction_is_not_set_and_the_person_hears_so(
    engine: Engine, script: Script
) -> None:
    job_id = await reported(engine, script)
    script.amend = reads(limits=["Spend at most $1"])
    script.work = follows(f"{GOOD} So it is.", "Spend at most")
    detail = await round_two(engine, job_id, "Spend at most $1 on it.")
    assert detail.limits.budget_usd != Decimal(1)
    [said] = [each.text for each in detail.decisions if "$1" in each.text]
    assert said == "“Spend at most $1” was not set as a limit. Change it under Limits."


@pytest.mark.parametrize("useless", [Reply(text="I cannot do that."), Reply(text="{}")])
async def test_words_nobody_could_read_are_in_force_as_they_are(
    engine: Engine, script: Script, useless: Reply
) -> None:
    job_id = await reported(engine, script)
    script.amend = lambda _: useless
    script.work = follows(FRENCH, "in French")
    detail = await round_two(engine, job_id, "Write it in French.")
    assert detail.status == JobStatus.COMPLETE
    assert len(detail.brief.clauses) == 1
    assert await engine.text(job_id, REPORT) == FRENCH


async def test_the_work_goes_on_beside_the_reading_and_the_checks_wait_for_it(
    engine: Engine, script: Script
) -> None:
    job_id = await reported(engine, script)
    read = reads({"words": "list the depots", "text": "It lists the depots"})
    script.amend = lambda request: read(request).delivered(seconds=2)
    script.work = follows(f"{GOOD} Depots: North and South.", "depots")
    order: list[str] = []
    respond = script._respond

    def noted(request):
        if request.wants("lines", "substantial"):
            order.append("reading")
        elif request.offers("submit"):
            order.append("work")
        elif request.wants("verdict", "quote"):
            order.append("check")
        return respond(request)

    script._respond = noted
    detail = await round_two(engine, job_id, "Also list the depots.")
    assert order.count("reading") == 1
    assert "work" in order[: order.index("check")]
    assert len(detail.brief.clauses) == 2
    assert {each.clause_id for each in detail.checks if each.clause_id} == {
        each.id for each in detail.brief.clauses
    }


# --- Rounds, whole ----------------------------------------------------------------------------


async def test_a_round_after_the_deadline_has_its_own_terms(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = writes_then_submits(filename=REPORT)
    engine.start()
    due = engine.clock.now() + timedelta(hours=1)
    job_id = await engine.add_job(limits={"deadline_at": due.isoformat(), "budget_usd": "5"})
    await engine.until_done(job_id)
    engine.clock.advance(7 * 24 * 3600)
    seen = len(script.work_requests)
    script.work = follows(FRENCH, "in French")
    other = f"{engine.gateway_id}/mock/responses"
    limits = Limits(budget_usd=Decimal(3))
    detail = await round_two(engine, job_id, "Write it in French.", model=other, limits=limits)
    assert detail.status == JobStatus.COMPLETE
    assert detail.limits.deadline_at is None
    assert {each.model for each in script.work_requests[seen:]} == {"mock/responses"}
    assert 0 < detail.spend.round_usd < detail.spend.spent_usd


async def test_a_round_is_stopped_and_the_earlier_result_stands(
    engine: Engine, script: Script
) -> None:
    job_id = await reported(engine, script)
    before = await engine.services.jobs.detail(job_id)

    def work(request):
        if len(request.results("write_deliverable")) < 2:
            return writes(request, FRENCH, REPORT)
        return use(request, "take_note", text="Still at it").delivered(seconds=15)

    script.work = work
    await engine.tell(job_id, CommandKind.REVISE, "Write it in French.")

    async def written() -> bool:
        return await engine.text(job_id, REPORT) == FRENCH

    await engine.until(written)
    reviews = sum(each.wants("verdict", "quote") for each in script.seen)
    engine.clock.advance(60)
    await engine.tell(job_id, CommandKind.CANCEL, keep="earlier", timing="now")
    await engine.until_status(job_id, JobStatus.COMPLETE)
    after = await engine.services.jobs.detail(job_id)
    assert await engine.text(job_id, REPORT) == GOOD
    assert after.headline == before.headline
    assert [each.status for each in after.rounds] == [RoundStatus.DONE, RoundStatus.SET_ASIDE]
    assert sum(each.wants("verdict", "quote") for each in script.seen) == reviews
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0


async def test_going_back_asks_no_model_when_all_was_checked_then(
    engine: Engine, script: Script
) -> None:
    job_id = await reported(engine, script)
    script.work = follows(FRENCH, "in French")
    await round_two(engine, job_id, "Write it in French.")
    engine.clock.advance(60)
    asked = len(script.seen)
    await engine.tell(job_id, CommandKind.REVISE, from_round=1)

    async def ended() -> bool:
        job = await engine.job(job_id)
        return job.round == 3 and job.status == JobStatus.COMPLETE

    await engine.until(ended, "the third round to end")
    assert await engine.text(job_id, REPORT) == GOOD
    assert len(script.seen) == asked


async def test_going_back_with_words_follows_them_too(engine: Engine, script: Script) -> None:
    job_id = await reported(engine, script)
    script.work = follows(FRENCH, "in French")
    await round_two(engine, job_id, "Write it in French.")
    engine.clock.advance(60)
    longer = f"{GOOD}\n\nThank you."

    def work(request):
        thanked = any("Thank you" in str(w.arguments) for w in request.results("write_deliverable"))
        return submits(request) if thanked else writes(request, longer, REPORT)

    script.work = work
    await engine.tell(job_id, CommandKind.REVISE, "Thank them.", from_round=1)

    async def ended() -> bool:
        job = await engine.job(job_id)
        return job.round == 3 and job.status == JobStatus.COMPLETE

    await engine.until(ended, "the third round to end")
    assert await engine.text(job_id, REPORT) == longer


async def test_an_instruction_that_is_taken_back_is_undone(engine: Engine, script: Script) -> None:
    job_id = await reported(engine, script)

    def work(request):
        text = str(request.messages)
        if "was taken back" in text:
            done = GOOD in str(request.messages[-1]) or request.messages[-1].role == "tool"
            return submits(request) if done else writes(request, f"{GOOD} Again.", REPORT)
        if "in French" in text and len(request.results("write_deliverable")) < 2:
            return writes(request, FRENCH, REPORT)
        return use(request, "take_note", text="Waiting").delivered(seconds=0.5)

    script.work = work
    command = await engine.tell(job_id, CommandKind.REVISE, "Write it in French.")

    async def written() -> bool:
        return await engine.text(job_id, REPORT) == FRENCH

    await engine.until(written)
    edit = CommandEdit(withdrawn=True)
    await engine.services.commands.change(job_id, command.id, edit, engine.owner)
    await engine.until_status(job_id, JobStatus.COMPLETE, JobStatus.PARTIAL)
    assert await engine.text(job_id, REPORT) == f"{GOOD} Again."
    told = [each.text for each in script.work_requests[-1].messages if each.role == "user"]
    assert any("This instruction was taken back" in each for each in told)


# --- Answers during the checks --------------------------------------------------------------------


async def checked_with_a_guess(engine: Engine, script: Script) -> tuple[str, str]:
    """A job in its checks, which take a while, with a guess that a person has not seen yet."""
    script.triage = substantial(open_points=[point("Leased buses, too?", "With leased buses")])
    script.work = follows(f"{GOOD} Only owned ones.", "only owned ones")
    review = script.review
    script.review = lambda request: review(request).delivered(seconds=1.5)
    engine.start()
    job_id = await engine.add_job()

    async def checking() -> bool:
        return any(each.wants("verdict", "quote") for each in script.seen)

    await engine.until(checking, "the checks to begin")
    [question] = await engine.questions(job_id)
    return job_id, question.id


async def test_a_yes_during_the_checks_costs_nothing(engine: Engine, script: Script) -> None:
    job_id, question = await checked_with_a_guess(engine, script)
    worked = len(script.work_requests)
    briefs = engine.services.briefs
    answered = await briefs.answer(job_id, question, "With leased buses", engine.owner)
    assert answered.agreed
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    assert outcome.guesses == []
    assert len(script.work_requests) == worked
    assert (await engine.job(job_id)).repairs == 0


async def test_a_no_during_the_checks_sends_the_work_back(engine: Engine, script: Script) -> None:
    job_id, question = await checked_with_a_guess(engine, script)
    briefs = engine.services.briefs
    await briefs.answer(job_id, question, "No, only owned ones", engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    assert "Only owned ones" in await engine.text(job_id, REPORT)


async def test_a_reader_that_goes_on_and_on_adds_only_so_much(
    engine: Engine, script: Script
) -> None:
    job_id = await reported(engine, script)
    text = "Spend at most $1 on it. " + " ".join(f"List depot {n}." for n in range(2, 60))
    script.amend = reads(
        *({"words": f"List depot {n}", "text": f"It lists depot {n}"} for n in range(2, 60)),
        limits=[f"Spend at most ${'1' if n % 2 else '1 on it'}" for n in range(300)],
    )
    script.work = follows(f"{GOOD} So it is.", "Spend at most")
    detail = await round_two(engine, job_id, text)
    assert len(detail.brief.clauses) == 1 + 6
    assert len([each for each in detail.decisions if "as a limit" in each.text]) == 2


async def test_a_fault_while_reading_is_not_paid_for_at_every_step(
    engine: Engine, script: Script, monkeypatch
) -> None:
    """Such as an answer that Dobby itself stumbles over. The instruction is in force as it is."""
    job_id = await reported(engine, script)
    asked: list[str] = []

    def stumbles(*_: Any) -> None:
        asked.append("")
        raise ValueError("a fault of our own")

    monkeypatch.setattr("dobby.engine.amending._read", stumbles)
    script.amend = reads({"words": "in French", "line": 1, "text": "It is in French"})

    def work(request):
        notes = len(request.results("take_note"))
        if notes < 5:
            return use(request, "take_note", text=f"Note {notes}")
        return follows(FRENCH, "in French")(request)

    script.work = work
    detail = await round_two(engine, job_id, "Write it in French.")
    assert detail.status == JobStatus.COMPLETE
    assert len(asked) == 2, "once beside the work, and once more before the checks"


# --- The last check of a round -------------------------------------------------------------------


def _honest(request: Any) -> Any:
    """Judges the language and the number of pages, by what the line says now."""
    content, _, asked = request.last_user.partition("Requirement: ")
    if "English" not in asked:
        return is_met(request)
    wanted = "Velmora exploite" if "in French" in asked else "Velmora runs"
    pages = content.count("Page ")
    if wanted in content and pages <= 2:
        return is_met(request)
    return answer(request, verdict="not_met", seen=f"It has {pages} pages.", quote="", picture=0)


@pytest.mark.parametrize(("pages", "status"), [(2, JobStatus.COMPLETE), (3, JobStatus.PARTIAL)])
async def test_half_of_a_line_that_was_changed_still_holds(
    engine: Engine, script: Script, pages: int, status: JobStatus
) -> None:
    line = {"text": "In English, at most two pages", "words": "how many", "how_checked": "Look."}
    script.triage = substantial(clauses=[line])
    script.review = _honest
    english = "Page 1\n\nVelmora runs 104 electric buses in passenger service."
    french = f"{FRENCH}\n\n" + "\n\n".join(f"Page {n} : {n} depots." for n in range(1, pages + 1))
    script.work = writes_then_submits(english, REPORT)
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    engine.clock.advance(60)

    script.amend = reads({"words": "Write it in French", "line": 1, "text": "In French"})

    def work(request):
        if len(request.results("write_deliverable")) < 2 and "in French" in str(request.messages):
            return writes(request, french, REPORT)
        return submits(request)

    script.work = work
    detail = await round_two(engine, job_id, "Write it in French.")
    assert detail.outcome is not None
    assert detail.outcome.status == status, detail.outcome.gaps
    job = await engine.job(job_id)
    if status == JobStatus.COMPLETE:
        assert job.repairs == 0, "in the first pass"
    else:
        [gap] = [each for each in detail.outcome.gaps if each.clause_id]
        assert gap.text == "“In English, at most two pages” is not met: it has 3 pages."
