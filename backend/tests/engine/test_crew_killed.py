"""The worker is killed around a word to assistants. Nothing is lost, and nothing happens twice."""

from collections import Counter

import pytest

from dobby.contract import CommandKind, EndedBy, JobStatus, StrandRole
from dobby.core.clock import SystemClock
from dobby.core.config import Settings
from dobby.store.tables import ClaimRow, DeliverableVersionRow, MessageRow, SourceRow, StrandRow
from tests.support.web import Site

from .delegation import (
    FINAL,
    REPORT,
    TOPICS,
    Assistants,
    pages,
    patient_lead,
    until_asked,
)
from .harness import Engine
from .script import Script
from .test_closing import closes, is_closing
from .test_crashes import Victim
from .test_whole_jobs import substantial

NEWS = "Only figures from 2024 count."


@pytest.fixture
def clock() -> SystemClock:
    return SystemClock()


@pytest.fixture
def world(site: Site, script: Script) -> Assistants:
    pages(site)
    script.triage = substantial()
    script.work = lambda request: closes(request) if is_closing(request) else patient_lead(request)
    script.assistant = crew = Assistants(site, notes=2, seconds=0.5)
    return crew


@pytest.mark.parametrize(
    "moment",
    [
        "routed",  # passed on, and nobody has read it
        "word_read",  # in the conversations, and nobody has answered
        "last_look",  # an assistant found nothing unread and was about to end
        "reported",  # a report is there, and the lead does not have it
        "waiting",  # the lead waits for the others
    ],
)
async def test_killed_with_a_word_on_its_way(
    engine: Engine, script: Script, settings: Settings, world: Assistants, moment: str
) -> None:
    victim = Victim(settings, at=moment)
    try:
        job_id = await engine.add_job()
        await until_asked(engine, script, 3)
        await engine.tell(job_id, CommandKind.STEER, NEWS)

        async def dead() -> bool:
            return victim.is_dead

        await engine.until(dead, "the worker to kill itself")
    finally:
        victim.die()
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    assert await engine.text(job_id, REPORT) == FINAL
    strands = await engine.rows(StrandRow, job_id)
    assert Counter(each.role for each in strands) == {StrandRole.LEAD: 1, StrandRole.ASSISTANT: 3}
    messages = await engine.rows(MessageRow, job_id)
    told = Counter(each.strand_id for each in messages if NEWS in str(each.raw))
    assert told == {each.id: 1 for each in strands}, "every word once in each conversation"
    assert len(await engine.rows(SourceRow, job_id)) == len(TOPICS)
    assert len(await engine.rows(ClaimRow, job_id)) == len(TOPICS)
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0


async def test_killed_between_two_closing_steps(
    engine: Engine, script: Script, settings: Settings, world: Assistants
) -> None:
    victim = Victim(settings)

    def work(request):
        if is_closing(request) and request.results("write_deliverable"):
            victim.die()
        return closes(request) if is_closing(request) else patient_lead(request)

    script.work = work
    try:
        job_id = await engine.add_job()
        await until_asked(engine, script, 3)
        await engine.tell(job_id, CommandKind.FINISH)

        async def dead() -> bool:
            return victim.deaths == 1

        await engine.until(dead, "the worker to be killed")
    finally:
        victim.die()
    engine.start()
    outcome = await engine.until_done(job_id)
    assert (outcome.ended_by, outcome.status) == (EndedBy.FINISH, JobStatus.COMPLETE)
    [file] = await engine.services.deliverables.of_job(job_id)
    async with engine.services.database.session() as session:
        assert await session.get(DeliverableVersionRow, (file.id, 2)) is None
    assert (await engine.text(job_id, REPORT)).count("[^c") == 3
