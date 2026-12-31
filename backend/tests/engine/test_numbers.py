"""What agents are given numbers for, and who is told what."""

import re
from datetime import timedelta

import pytest
from mock_gateway.reply import Reply
from pydantic import ValidationError

from dobby.contract import CommandKind, CommandStatus, CommandTiming, JobStatus, StrandRole
from dobby.engine.agents import lead_strand
from dobby.engine.assembly import build_kit
from dobby.engine.crew import Crew
from dobby.engine.inbox import apply
from dobby.engine.kit import Hold
from dobby.engine.log import tell
from dobby.engine.records import load_strand
from dobby.store.tables import CommandRow, MessageKind, MessageRow, StrandRow, ToolCallRow
from dobby.tools.finishing import Assignment

from .harness import Engine
from .script import Script, submits, use
from .test_whole_jobs import substantial, writes_then_submits


async def test_assistants_that_call_tools_at_the_same_moment(
    engine: Engine, script: Script
) -> None:
    """Every call of a job has a number of its own, whoever made it."""
    names = ("Birch", "Cedar", "Alder")

    def work(request):
        if not (reports := request.results("delegate")):
            assignments = [
                {"title": name, "task": "Find the depots.", "lines": [1], "report": "A table"}
                for name in names
            ]
            return use(request, "delegate", assignments=assignments)
        assert re.findall("## (.+)", reports[0].text) == list(names)
        return writes_then_submits(filename="Bus report.md")(request)

    def assistant(request):
        told = str(request.messages)
        assert "The report should look like this:" in told
        if not request.results("list_files"):
            twice = use(request, "list_files").calls + use(request, "list_files").calls
            return Reply(calls=twice).delivered(seconds=0.2)
        return submits(request)

    script.triage = substantial()
    script.work, script.assistant = work, assistant
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    calls = await engine.rows(ToolCallRow, job_id)
    assert len([each for each in calls if each.tool == "list_files"]) == 6
    assert sorted(each.number for each in calls) == list(range(1, len(calls) + 1))
    [delegated] = [each for each in calls if each.tool == "delegate"]
    strands = await engine.rows(StrandRow, job_id)
    assistants = {each.id: each for each in strands if each.role == "assistant"}
    assert set(delegated.data["reported"]) == set(assistants)
    assert [each.lines for each in assistants.values()] == [[1]] * 3
    kinds = {each.role: each.kind for each in await engine.rows(MessageRow, job_id)}
    assert (kinds["assistant"], kinds["tool"]) == ("said", "result")


async def test_a_word_to_one_assistant_is_not_shown_to_the_lead(engine: Engine) -> None:
    kit = build_kit(engine.services)
    job_id = await engine.add_job()
    lease = await kit.leases.claim(1)
    assert lease is not None
    hold = Hold(kit, lease)
    lead = await lead_strand(hold)
    async with hold.write() as (session, job):
        now = engine.services.clock.now()
        birch = StrandRow(
            job_id=job_id, role=StrandRole.ASSISTANT, title="Birch", model="m", created_at=now
        )
        session.add(birch)
        for number, (text, to) in enumerate(
            (("To all", None), ("To Birch", birch.id), ("To the lead", lead.id)), start=1
        ):
            session.add(
                CommandRow(
                    job_id=job_id,
                    number=number,
                    kind=CommandKind.STEER,
                    timing=CommandTiming.AFTER_STEP,
                    text=text,
                    strand_id=to,
                    status=CommandStatus.APPLIED,
                    by="Ann",
                    at=now,
                    applied_at=now - timedelta(minutes=1) if to is None else now,
                )
            )
        await tell(session, birch, "Ann said: To Birch", MessageKind.WORD, step=1, at=now)
        await session.flush()
        told = {}
        for each in (lead, birch):
            records = await load_strand(session, job, each)
            told[each.title] = [*(command.text for command in records.commands), *records.told]
    assert told == {
        lead.title: ["To all", "To the lead"],
        "Birch": ["To all", "Ann said: To Birch"],
    }


async def test_instructions_that_reopen_a_job_together_are_of_the_round_they_open(
    engine: Engine,
) -> None:
    """All of them arrived in the moment in which the job ended, and only the first finds it so."""
    kit = build_kit(engine.services)
    job_id = await engine.add_job()
    lease = await kit.leases.claim(1)
    assert lease is not None
    hold = Hold(kit, lease)
    for text in ("In French.", "Only two pages."):
        await engine.tell(job_id, CommandKind.STEER, text)
    async with hold.write() as (_, job):
        job.status = JobStatus.COMPLETE
    assert await apply(hold, Crew(hold))
    async with hold.write() as (_, job):
        assert job.round == 2
    commands = await engine.rows(CommandRow, job_id)
    assert [(each.status, each.round) for each in commands] == [("applied", 2)] * 2


async def test_a_line_that_no_brief_can_have_is_told_to_the_agent() -> None:
    """The table could not hold the number, and the agent would hear of a fault in Dobby."""
    with pytest.raises(ValidationError, match="less than or equal to"):
        Assignment(title="Birch", task="Find the depots.", lines=[10**12])
