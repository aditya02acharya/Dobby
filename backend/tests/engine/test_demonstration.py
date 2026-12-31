"""The demonstration models play a whole job through the real engine, sandbox and checks."""

import time
from collections.abc import Generator

import httpx2
import pytest
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway

from dobby.contract import (
    FINAL_STATUSES,
    ActionDecision,
    ActionStatus,
    CheckStatus,
    CommandKind,
    DeliverableKind,
    JobMode,
    JobStatus,
    Outcome,
    Support,
)
from dobby.jobs.agreement import read_brief
from dobby.services import Services
from dobby.store.tables import ActionRow, OutcomeRow, QuestionRow, SourceRow, ToolCallRow
from tests.support import sandbox
from tests.support.smtp import MailServer

from .harness import Engine

pytestmark = pytest.mark.skipif(not sandbox.available(), reason="needs the sandbox image")

REQUEST = (
    "How many electric buses does Velmora really run, and what will the programme cost? Write a "
    "short briefing for the transport committee, with a workbook of the figures."
)


@pytest.fixture(scope="module")
def running() -> Generator[tuple[str, str]]:
    with sandbox.running_sandbox() as (url, token):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if httpx2.get(f"{url}/health", timeout=2).status_code == 200:
                    break
            except httpx2.HTTPError:
                pass
            time.sleep(0.2)
        yield url, token


@pytest.fixture
def sandbox_address(running: tuple[str, str]) -> tuple[str, str]:
    return running


@pytest.fixture
def gateway_url() -> Generator[str]:
    """The mock gateway as it ships, with nothing added by a test."""
    with running_gateway(MockSettings()) as url:
        yield url


@pytest.fixture
def product(services: Services) -> Services:
    return services  # every check there is


@pytest.fixture
async def demo(engine: Engine) -> Engine:
    """As the first start with DOBBY_GATEWAY_PRESET=demo leaves it."""
    services = engine.services
    unset = (await services.preferences.get()).model_copy(update={"default_model": None})
    await services.preferences.put(unset, engine.owner.name)
    await services.starter_models.use(engine.gateway_id)
    settings = await services.preferences.get()
    assert settings.default_model == f"{engine.gateway_id}/demo/lead"
    assert settings.review_model == f"{engine.gateway_id}/demo/reviewer"
    return engine


async def add_job(engine: Engine, request: str) -> str:
    settings = await engine.services.preferences.get()
    return await engine.add_job(request, model=settings.default_model)


async def about(engine: Engine, job_id: str) -> str:
    """Everything that explains an outcome nobody expected."""
    checks = await engine.services.checks.list(job_id)
    lines = [f"{each.name}: {each.status.value}: {each.summary}" for each in checks]
    calls = await engine.rows(ToolCallRow, job_id)
    lines += [f"{each.tool} {each.state}: {(each.error or each.result)[:400]}" for each in calls]
    return "\n".join(lines)


async def test_the_demonstration_plays_a_whole_job(demo: Engine, mail: MailServer) -> None:
    engine = demo
    engine.start()
    job_id = await add_job(engine, REQUEST)

    job = await engine.until_status(job_id, JobStatus.WAITING, *FINAL_STATUSES)
    assert (job.status, job.waiting_for) == (JobStatus.WAITING, "approval"), await about(
        engine, job_id
    )
    assert job.repairs == 1, "one check failed on the first draft and was put right"
    (action,) = await engine.rows(ActionRow, job_id)
    assert action.status == ActionStatus.PROPOSED
    assert not mail.raw, "nothing is sent before a person approves"
    decision = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await engine.services.actions.decide(action.id, decision, engine.owner)

    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, f"{outcome}\n{await about(engine, job_id)}"
    assert not outcome.gaps
    checks = await engine.services.checks.list(job_id)
    assert not [each.name for each in checks if each.status != CheckStatus.PASSED], await about(
        engine, job_id
    )

    job = await engine.job(job_id)
    assert (job.mode, job.title) == (
        JobMode.SUBSTANTIAL,
        "Electric buses in Velmora (demonstration)",
    )
    async with engine.services.database.session() as session:
        brief = await read_brief(session, job_id)
    assert {clause.origin for clause in brief.clauses} == {"read", "assumed"}
    asked = [each for each in await engine.questions(job_id) if each.asked]
    assert [(each.changes, bool(each.assumption)) for each in asked] == [("recipient", True)]

    assert len(await engine.rows(SourceRow, job_id)) == 5
    claims = await engine.services.evidences.of_job(job_id)
    assert len(claims) == 8, await about(engine, job_id)
    assert all(e.located == "exact" for claim in claims for e in claim.evidence), claims
    assert all(e.support == Support.SUPPORTED for claim in claims for e in claim.evidence)

    kinds = {each.kind: each for each in await engine.services.deliverables.of_job(job_id)}
    assert set(kinds) == {DeliverableKind.DOCUMENT, DeliverableKind.SPREADSHEET}
    briefing = await engine.text(job_id, kinds[DeliverableKind.DOCUMENT].filename)
    assert "TODO" not in briefing
    assert "€4 million" in briefing
    assert kinds[DeliverableKind.DOCUMENT].current_version == 2

    (sent,) = mail.messages
    assert sent["To"] == "clerk@velmora.example"
    assert (await engine.rows(ActionRow, job_id))[0].status == ActionStatus.CONFIRMED


async def test_the_demonstration_answers_a_question(demo: Engine) -> None:
    engine = demo
    engine.start()
    job_id = await add_job(engine, "How many electric buses run in Velmora?")
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, f"{outcome}\n{await about(engine, job_id)}"
    assert (await engine.job(job_id)).mode == JobMode.DIRECT
    answer = await engine.text(job_id)
    assert "104 electric buses in passenger service.[^c" in answer


async def test_a_request_about_something_else_is_not_called_complete(demo: Engine) -> None:
    """The script cannot do other work, and the checks say so instead of playing along."""
    engine = demo
    engine.start()
    job_id = await add_job(engine, "What is the capital of France?")
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.PARTIAL, f"{outcome}\n{await about(engine, job_id)}"
    assert any("rehearsed" in gap.text for gap in outcome.gaps), outcome.gaps
    assert (await engine.job(job_id)).title.startswith("Not your request: this demonstration")
    (first, *_) = await engine.rows(ToolCallRow, job_id)
    assert first.tool == "record_progress"
    assert "cannot do what you asked" in first.arguments["text"]


async def test_an_instruction_the_script_cannot_follow_is_not_called_done(demo: Engine) -> None:
    engine = demo
    engine.start()
    job_id = await add_job(engine, "How many electric buses run in Velmora?")
    await engine.until_done(job_id)
    await engine.tell(job_id, CommandKind.REVISE, "Add the number of trams.")

    async def second() -> Outcome | None:
        rows = await engine.rows(OutcomeRow, job_id)
        return await engine.outcome(job_id) if len(rows) == 2 else None

    outcome = await engine.until(second, "a second outcome")
    assert outcome.status == JobStatus.PARTIAL, f"{outcome}\n{await about(engine, job_id)}"
    assert any("cannot follow it" in gap.finding for gap in outcome.gaps), outcome.gaps


async def test_no_email_is_prepared_when_the_person_wants_none(
    demo: Engine, mail: MailServer
) -> None:
    engine = demo
    engine.start()
    job_id = await add_job(engine, REQUEST)

    async def asked() -> QuestionRow | None:
        return next((each for each in await engine.questions(job_id) if each.asked), None)

    question = await engine.until(asked, "the question")
    answer = "Nobody: do not prepare an email"
    await engine.services.briefs.answer(job_id, question.id, answer, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, f"{outcome}\n{await about(engine, job_id)}"
    assert not await engine.rows(ActionRow, job_id)
