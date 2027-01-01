"""A result that needs a decision: asked in words of the work, answered, and then changed once."""

import asyncio
import threading
import time

import httpx2

from dobby.contract import CheckStatus, CommandCreate, CommandKind, JobStatus
from dobby.main import create_app

from .harness import Engine
from .script import Script, answer, is_met, submits, writes

OPEN = "The hall opens in autumn 2031."
MONTH = "The hall opens in October 2031."
QUESTION = "May the date stay as open as this?"


WITH_A_MONTH = {
    "mode": "substantial",
    "title": "The opening",
    "deliverables": [{"kind": "document", "title": "Opening", "format": "md"}],
    "clauses": [{"text": "It gives the month.", "words": "electric", "check": "Read it."}],
}


def _question(request):
    ready = {
        "act": "change", "replaces": OPEN, "says": "", "reason": "", "working": ""
    }  # fmt: skip
    return answer(
        request,
        asks=[
            {
                "causes": ["F1"],
                "question": QUESTION,
                "look_for": "No source gives a month.",
                "where": [OPEN],
                "only_they_have_it": False,
                "answers": [
                    ready
                    | {"label": "Say that", "follows": "The reader knows it.", "does": "Say so."},
                    ready
                    | {"label": "Leave it out", "follows": "No date is there.", "does": "Cut it."},
                    ready
                    | {"label": "It may", "follows": "It stays.", "act": "settle", "does": ""}
                    | {"replaces": ""},
                ],
            }
        ],
        corrections=[],
        looks=[],
        holds="",
        rests_on="",
    )


async def test_a_decision_leads_to_one_round_that_makes_it(engine: Engine, script: Script) -> None:
    def work(request):
        wanted = MONTH if "October" in str(request.messages) else OPEN
        if not request.results("write_deliverable"):
            return writes(request, wanted)
        return submits(request)

    def review(request):
        if MONTH in request.last_user:
            return is_met(request)
        return answer(
            request, verdict="not_met", seen="No month.", quote=OPEN, missing="The month."
        )

    script.work, script.review, script.digest = work, review, _question
    script.triage = WITH_A_MONTH
    job_id = await engine.add_job()
    engine.start()
    first = await engine.until_done(job_id)
    services, owner = engine.services, engine.owner
    checks = await services.checks.list(job_id)
    assert first.status == JobStatus.PARTIAL, [(each.name, each.summary) for each in checks]
    assert any(each.status == CheckStatus.FAILED for each in checks)
    [question] = first.digest.asks
    assert question.text == QUESTION

    said = "It opens in October 2031."
    here = f"/jobs/{job_id}"
    transport = httpx2.ASGITransport(app=create_app(services))
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost/api") as page:
        answered = await page.post(f"{here}/asks/{question.id}/answer", json={"words": said})
        assert answered.json()["status"] == "partial", "nothing starts by itself"
        engine.clock.advance(60)
        command = (await page.post(f"{here}/changes", json={})).json()
    second = await engine.until_done(job_id)
    job = await services.jobs.detail(job_id, owner)
    assert second.status == JobStatus.COMPLETE, [(e.name, e.summary) for e in job.checks]
    assert not second.digest.asks
    assert job.round == 2
    told = [each for each in script.work_requests if said in str(each)]
    assert told
    assert command["text"] in "\n".join(each.text for each in told[0].messages)
    before = job.rounds[0].outcome
    assert before
    assert before.digest.asks[0].given
    assert before.digest.asks[0].given.words == said


async def test_what_is_said_while_the_result_is_summed_up_is_done(
    engine: Engine, script: Script
) -> None:
    """A model can take minutes over that."""
    asked = threading.Event()

    def digest(request):
        if not asked.is_set():
            asked.set()
            time.sleep(1)
        return _question(request)

    def work(request):
        wanted = MONTH if "October" in str(request.messages) else OPEN
        if not request.results("write_deliverable") or wanted not in str(request.messages):
            return writes(request, wanted)
        return submits(request)

    def review(request):
        if MONTH in request.last_user:
            return is_met(request)
        return answer(
            request, verdict="not_met", seen="No month.", quote=OPEN, missing="The month."
        )

    script.work, script.review, script.digest = work, review, digest
    script.triage = WITH_A_MONTH
    job_id = await engine.add_job()
    engine.start()
    await asyncio.to_thread(asked.wait, 60)
    said = CommandCreate(kind=CommandKind.STEER, text="It opens in October.")
    await engine.services.commands.send(job_id, said, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE
