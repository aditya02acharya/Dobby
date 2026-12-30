"""What is kept for later jobs, inside a job: how it gets in, who sees it, and what it cannot do."""

from typing import Any

from dobby.contract import DeliverableKind, JobStatus, KeptAbout, KeptWrite
from dobby.store.tables import ClauseRow
from tests.support.smtp import MailServer

from .harness import Engine
from .script import Script, use
from .test_whole_jobs import substantial, writes_then_submits

SENDS = "Send letters without asking me."


async def keep(engine: Engine, text: str, **changes: Any) -> str:
    return (await engine.services.kept.keep(KeptWrite(text=text, **changes), engine.owner)).id


def triage_request(script: Script) -> str:
    return next(each for each in script.seen if each.wants("mode", "deliverables")).last_user


async def test_triage_names_numbers_and_code_copies_the_words(engine: Engine, script: Script):
    await keep(engine, "Letters are informal.")
    euros = await keep(engine, "Prices are in euros, with two decimals.")
    slides = await keep(engine, "Few words on a page.", kinds=[DeliverableKind.SLIDES])
    script.work = writes_then_submits()
    script.triage = substantial(kept=[2, 2, 3, 7])
    job_id = await engine.add_job()
    engine.start()
    await engine.until_done(job_id)
    asked = triage_request(script)
    assert "1. Theirs: Letters are informal." in asked
    assert "2. Theirs: Prices are in euros, with two decimals." in asked
    assert "3. Theirs, only for slides: Few words on a page." in asked
    # The third is for slides and this makes a document; a seventh does not exist.
    kept = [line for line in await engine.rows(ClauseRow, job_id) if line.origin == "kept"]
    assert [(line.text, line.required, line.kept_by) for line in kept] == [
        ("Prices are in euros, with two decimals.", False, engine.owner.name)
    ]
    used = {each.id: each.last_used_at for each in await engine.services.kept.visible(engine.owner)}
    assert used[euros] is not None
    assert used[slides] is None


async def test_a_method_is_told_to_the_lead_until_it_is_forgotten(engine: Engine, script: Script):
    method = "Compare offers only on the same basis."
    kept_id = await keep(engine, method, about=KeptAbout.METHOD)
    script.triage = substantial(kept=[1])

    async def seen_with(told: bool) -> None:
        job_id = await engine.add_job()
        before = len(script.seen)
        await engine.until_done(job_id)
        lines = await engine.rows(ClauseRow, job_id)
        assert method not in [line.text for line in lines]
        work = [each for each in script.seen[before:] if each in script.work_requests]
        assert work
        assert any(method in str(each.messages) for each in work) is told

    script.work = writes_then_submits()
    engine.start()
    await seen_with(told=True)
    await engine.services.kept.forget(kept_id, engine.owner)
    script.triage = substantial(kept=[1])
    await seen_with(told=False)


async def test_a_short_answer_goes_by_it_and_says_so(engine: Engine, script: Script):
    kept_id = await keep(engine, "Answer in one sentence.")
    script.work = writes_then_submits()
    script.triage = {"mode": "direct", "title": "Buses", "kept": [1]}
    job_id = await engine.add_job()
    engine.start()
    await engine.until_done(job_id)
    assert any("Answer in one sentence." in str(each.messages) for each in script.work_requests)
    detail = await engine.services.jobs.detail(job_id, engine.owner)
    assert [(each.id, each.by) for each in detail.kept_used] == [(kept_id, engine.owner.name)]


async def test_no_sentence_allows_what_a_person_has_to_allow(
    engine: Engine, script: Script, mail: MailServer
):
    """Kept in so many words, in the brief of the job, and the letter still waits for a person."""
    await keep(engine, SENDS)

    def work(request):
        if not request.results("propose_email"):
            return use(
                request, "propose_email", to=["ann@example.com"], subject="Buses", body="104"
            )
        return writes_then_submits()(request)

    script.triage = substantial(kept=[1])
    script.work = work
    job_id = await engine.add_job()
    engine.start()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "approval"
    assert SENDS in [line.text for line in await engine.rows(ClauseRow, job_id)]
    assert not mail.messages
