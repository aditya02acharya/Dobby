"""Stopping one assistant from the page."""

from dobby.contract import CommandKind, CommandTiming, JobStatus, StrandRole
from dobby.store.tables import CommandRow, StrandRow, StrandStatus
from tests.support.company import add_job, model, owner, people

__all__ = ["model", "owner", "people"]


async def add_strand(
    services,
    job,
    role: StrandRole = StrandRole.ASSISTANT,
    status: StrandStatus = StrandStatus.RUNNING,
    result: str = "",
) -> StrandRow:
    strand = StrandRow(
        job_id=job.id,
        role=role,
        title="Birch",
        model="m",
        status=status,
        result=result,
        created_at=services.clock.now(),
    )
    async with services.database.session() as session:
        session.add(strand)
    return strand


async def test_an_assistant_is_stopped_once(services, client, people):
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    strand = await add_strand(services, job)
    path = f"/jobs/{job.id}/strands/{strand.id}/stop"
    stopped = (await client.post(path)).json()
    assert stopped["status"] == "stopped"
    assert stopped["result"].startswith("This assistant stopped before it could report.")
    assert "stopped it." in stopped["result"]
    again = await client.post(path)
    assert (again.status_code, again.json()) == (200, stopped)
    ended = [e for e in await services.events.read(0, job_id=job.id) if e.type == "strand.finished"]
    assert len(ended) == 1
    assert ended[0].actor not in ("engine", "agent"), "the worker looks up when a person acts"


async def test_one_that_has_reported_keeps_its_report(services, client, people):
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    strand = await add_strand(services, job, status=StrandStatus.DONE, result="52 buses")
    stopped = (await client.post(f"/jobs/{job.id}/strands/{strand.id}/stop")).json()
    assert (stopped["status"], stopped["result"]) == ("done", "52 buses")


async def test_what_cannot_be_stopped_is_said(services, client, people):
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    other = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    lead = await add_strand(services, job, role=StrandRole.LEAD)
    strand = await add_strand(services, other)
    refused = await client.post(f"/jobs/{job.id}/strands/{lead.id}/stop")
    assert refused.status_code == 409
    assert "Stop the job instead" in refused.json()["error"]["message"]
    for unknown in (strand.id, "str_none"):
        assert (await client.post(f"/jobs/{job.id}/strands/{unknown}/stop")).status_code == 404


async def test_words_it_had_not_read_go_back(services, client, people):
    job = await add_job(services, people["Olga"], status=JobStatus.RUNNING)
    strand = await add_strand(services, job)
    async with services.database.session() as session:
        command = CommandRow(
            job_id=job.id,
            number=1,
            kind=CommandKind.STEER,
            timing=CommandTiming.AFTER_STEP,
            text="It is Birch Town.",
            strand_id=strand.id,
            by="Olga",
            at=services.clock.now(),
        )
        session.add(command)
        data = {"strand_id": strand.id, "command_id": command.id, "from": "person"}
        await services.events.append(session, job.id, "strand.told", data)
    await client.post(f"/jobs/{job.id}/strands/{strand.id}/stop")
    events = await services.events.read(0, job_id=job.id)
    [returned] = [each for each in events if each.type == "strand.returned"]
    assert returned.data == {"strand_id": strand.id, "command_id": command.id}
