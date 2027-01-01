"""Somebody is asked to send a file once the checks have looked at it, and never before."""

from typing import Any

import pytest
from mock_gateway.request import ModelRequest

from dobby.checks.context import CheckContext
from dobby.checks.kinds.every_file import NothingUnfinished
from dobby.checks.registry import CheckResult, failed, passed
from dobby.contract import ActionDecision, ActionStatus, JobStatus
from dobby.services import Services
from tests.support.smtp import MailServer

from .harness import Engine, with_few_checks
from .script import Reply, Script, submits, use, writes
from .test_whole_jobs import GOOD, substantial

FILE = "answer.md"


class Looks(NothingUnfinished):
    """Finds the word DRAFT, and keeps what the desk asked for while it looked."""

    key = "citations_located"  # of one that `with_few_checks` leaves out, for its words
    needs: list[Any]
    services: Services

    async def run(self, ctx: CheckContext) -> CheckResult:
        owner = (await self.services.people.everyone())[0]
        self.needs += (await self.services.desks.read(owner)).attention
        self.needs += [(await self.services.jobs.card(ctx.records.job.id)).needs or None]
        return failed("It is a draft.") if "DRAFT" in await ctx.text() else passed("It is done.")


@pytest.fixture
def looks(services: Services) -> Looks:
    checker = Looks()
    checker.needs, checker.services = [], services
    return checker


@pytest.fixture
def product(services: Services, looks: Looks) -> Services:
    return with_few_checks(services, looks)


def sends(request: ModelRequest) -> Reply:
    return use(
        request,
        "propose_email",
        to=["ann@example.com"],
        subject="Buses",
        body="Here it is.",
        attachments=[{"filename": FILE, "format": "md"}],
    )


async def test_the_file_is_checked_and_mended_before_anybody_is_asked(
    engine: Engine, script: Script, mail: MailServer, looks: Looks
) -> None:
    def work(request: ModelRequest) -> Reply:
        written, sent = (
            len(request.results(tool)) for tool in ("write_deliverable", "propose_email")
        )
        told = any("It is a draft." in each.text for each in request.messages)
        again = any("changed after this was proposed" in each.text for each in request.messages)
        if not written:
            return writes(request, f"DRAFT. {GOOD}", FILE)
        if not sent:
            return sends(request)
        if told and written == 1:
            return writes(request, GOOD, FILE)
        if again and sent == 1:
            return sends(request)
        return submits(request)

    script.triage, script.work = substantial(), work
    engine.start()
    job_id = await engine.add_job()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "approval"
    assert len(looks.needs) >= 2
    assert not any(looks.needs), "nobody is asked while the file is being checked"
    first, second = await engine.services.actions.of_job(job_id)
    assert (first.status, second.status) == (ActionStatus.VOIDED, ActionStatus.PROPOSED)
    [asked] = (await engine.services.desks.read(engine.owner)).attention
    assert asked.action
    assert asked.action.id == second.id
    assert (await engine.services.jobs.card(job_id)).needs == 1
    assert not mail.messages

    yes = ActionDecision(approve=True, fingerprint=second.fingerprint)
    await engine.services.actions.decide(second.id, yes, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert len(mail.messages) == 1
    assert outcome.sent == [second.id]


async def test_a_letter_without_a_file_is_asked_about_while_the_work_goes_on(
    engine: Engine, script: Script
) -> None:
    def work(request: ModelRequest) -> Reply:
        if not request.results("propose_email"):
            return use(request, "propose_email", to=["a@example.com"], subject="Buses", body="Hi")
        return submits(request).delivered(seconds=3)

    script.triage, script.work = substantial(), work
    engine.start()
    job_id = await engine.add_job()

    async def is_asked() -> bool:
        return bool((await engine.services.desks.read(engine.owner)).attention)

    await engine.until(is_asked)
    assert (await engine.job(job_id)).status == JobStatus.RUNNING


async def test_a_file_that_was_never_put_right_is_asked_about_with_its_fault(
    engine: Engine, script: Script, mail: MailServer
) -> None:
    def work(request: ModelRequest) -> Reply:
        if not request.results("write_deliverable"):
            return writes(request, f"DRAFT. {GOOD}", FILE)
        return submits(request) if request.results("propose_email") else sends(request)

    script.triage, script.work = substantial(), work
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    [asked] = (await engine.services.desks.read(engine.owner)).attention
    assert asked.action
    assert asked.action.exposure[0] == "The checks of “Bus report” failed: It is a draft."
    no = ActionDecision(approve=False, fingerprint=asked.action.fingerprint)
    await engine.services.actions.decide(asked.action.id, no, engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.PARTIAL
    assert not mail.messages
