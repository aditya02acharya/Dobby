import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select

from dobby.contract import (
    CommandCreate,
    CommandKind,
    CommandStatus,
    JobStatus,
    Limits,
    Phase,
    StrandRole,
)
from dobby.core.errors import Conflict, Forbidden, Invalid, NotFound
from dobby.store.tables import CommandRow, JobRow, StrandRow
from tests.support.company import add_job, read_job


async def send(services, job_id, person, kind: CommandKind, text: str = "", **more):
    wanted = CommandCreate(kind=kind, text=text, **more)
    return await services.commands.send(job_id, wanted, person)


async def statuses(services, job_id) -> list[tuple[str, str]]:
    query = select(CommandRow).where(CommandRow.job_id == job_id).order_by(CommandRow.id)
    async with services.database.session() as session:
        return [(row.kind.value, row.status.value) for row in await session.scalars(query)]


@pytest.fixture
async def running(services, people):
    """A job that a worker is acting on."""
    lease = services.clock.now() + timedelta(seconds=45)
    row = await add_job(
        services, people["Ann"], status=JobStatus.RUNNING, lease_owner="w1", lease_until=lease
    )
    return row.id


async def test_a_worker_applies_instructions_itself(services, people, running):
    command = await send(services, running, people["Ann"], CommandKind.PAUSE)
    assert command.status == CommandStatus.RECEIVED
    row = await read_job(services, running)
    assert (row.status, row.lease_owner) == (JobStatus.RUNNING, "w1")
    [event] = await services.events.read(job_id=running)
    assert (event.type, event.data["command_id"]) == ("command.received", command.id)


async def test_pausing_and_resuming_work_without_a_worker(services, people):
    row = await add_job(services, people["Ann"], epoch=4)
    paused = await send(services, row.id, people["Ann"], CommandKind.PAUSE)
    assert paused.status == CommandStatus.APPLIED
    now = await read_job(services, row.id)
    assert (now.status, now.epoch) == (JobStatus.PAUSED, 5)  # an old worker may no longer act
    assert now.activity == "Paused by Ann."  # others see it too
    await send(services, row.id, people["Ann"], CommandKind.RESUME)
    now = await read_job(services, row.id)
    assert (now.status, now.activity) == (JobStatus.QUEUED, "")


async def test_taking_back_a_pause_that_has_not_happened(services, people, running):
    await send(services, running, people["Ann"], CommandKind.PAUSE)
    resumed = await send(services, running, people["Ann"], CommandKind.RESUME)
    assert resumed.status == CommandStatus.APPLIED
    assert await statuses(services, running) == [("pause", "superseded"), ("resume", "applied")]


async def test_an_instruction_wakes_a_waiting_job(services, people):
    row = await add_job(services, people["Ann"], status=JobStatus.WAITING, waiting_for="question")
    await send(services, row.id, people["Ann"], CommandKind.STEER, "Only look at 2026.")
    now = await read_job(services, row.id)
    assert (now.status, now.waiting_for) == (JobStatus.QUEUED, "")


async def test_an_instruction_to_a_paused_job_waits_with_it(services, people):
    row = await add_job(services, people["Ann"], status=JobStatus.PAUSED)
    command = await send(services, row.id, people["Ann"], CommandKind.STEER, "Be brief.")
    assert command.status == CommandStatus.RECEIVED
    assert (await read_job(services, row.id)).status == JobStatus.PAUSED


async def test_cancelling_overtakes_everything_and_nothing_follows_it(services, people, running):
    ann = people["Ann"]
    await send(services, running, ann, CommandKind.STEER, "Also look at Oslo.")
    await send(services, running, ann, CommandKind.PAUSE)
    await send(services, running, ann, CommandKind.CANCEL)
    assert await statuses(services, running) == [
        ("steer", "superseded"),
        ("pause", "superseded"),
        ("cancel", "received"),
    ]
    with pytest.raises(Conflict, match="being cancelled"):
        await send(services, running, ann, CommandKind.STEER, "Wait!")


async def test_finishing_leaves_no_instruction_about_further_work(services, people, running):
    await send(services, running, people["Ann"], CommandKind.STEER, "Also look at Oslo.")
    await send(services, running, people["Ann"], CommandKind.FINISH)
    assert await statuses(services, running) == [("steer", "superseded"), ("finish", "received")]


async def test_only_a_revision_reopens_an_ended_job(services, people):
    ended = await add_job(
        services,
        people["Ann"],
        status=JobStatus.PARTIAL,
        phase=Phase.DONE,
        repairs=2,
        finished_at=services.clock.now(),
    )
    with pytest.raises(Conflict, match="Send a revision"):
        await send(services, ended.id, people["Ann"], CommandKind.STEER, "More.")
    await send(services, ended.id, people["Ann"], CommandKind.REVISE, "Add the missing prices.")
    row = await read_job(services, ended.id)
    assert (row.status, row.phase, row.round, row.repairs, row.finished_at) == (
        JobStatus.QUEUED,
        Phase.WORK,
        ended.round + 1,
        0,
        None,
    )


async def test_instructions_that_make_no_sense_now_are_refused(services, people, running):
    ann = people["Ann"]
    with pytest.raises(Conflict, match="not paused"):
        await send(services, running, ann, CommandKind.RESUME)
    with pytest.raises(Invalid, match="what should change"):
        await send(services, running, ann, CommandKind.STEER, "  ")
    with pytest.raises(Invalid, match="no longer part"):
        await send(services, running, ann, CommandKind.STEER, "This.", clause_id="cls_other")


async def test_only_the_requester_and_owners_steer(services, people, running):
    with pytest.raises(NotFound):
        await send(services, running, people["Max"], CommandKind.CANCEL)
    await send(services, running, people["Olga"], CommandKind.PAUSE)


async def test_a_requester_who_became_a_viewer_no_longer_steers(services, people, running):
    ann = people["Ann"].model_copy(update={"role": "viewer"})
    with pytest.raises(Forbidden):
        await send(services, running, ann, CommandKind.PAUSE)


async def test_resuming_works_while_the_worker_still_holds_the_paused_job(services, people):
    lease = services.clock.now() + timedelta(seconds=45)
    row = await add_job(
        services, people["Ann"], status=JobStatus.PAUSED, lease_owner="w1", lease_until=lease
    )
    command = await send(services, row.id, people["Ann"], CommandKind.RESUME)
    assert command.status == CommandStatus.APPLIED
    assert (await read_job(services, row.id)).status == JobStatus.QUEUED


async def test_a_revision_is_not_lost_in_a_cancellation(services, people, running):
    """The status changes before the worker has settled its cancel command."""
    await send(services, running, people["Ann"], CommandKind.CANCEL)
    async with services.database.session() as session:
        (await session.get_one(JobRow, running)).status = JobStatus.CANCELLED
    with pytest.raises(Conflict, match="being cancelled"):
        await send(services, running, people["Ann"], CommandKind.REVISE, "Go on, please.")


async def test_instructions_are_numbered_and_belong_to_a_round(services, people, running):
    ann = people["Ann"]
    said = [await send(services, running, ann, CommandKind.STEER, f"Point {n}") for n in (1, 2)]
    assert [(each.number, each.round) for each in said] == [(1, 1), (2, 1)]
    async with services.database.session() as session:
        job = await session.get_one(JobRow, running)
        job.status, job.lease_until = JobStatus.COMPLETE, None
    revision = await send(services, running, ann, CommandKind.REVISE, "In French.")
    assert (revision.number, revision.round) == (3, 2)
    assert (await services.jobs.detail(running)).round == 2


async def test_two_who_speak_at_once_get_two_numbers(services, people, running):
    said = await asyncio.gather(
        *(send(services, running, people[who], CommandKind.STEER, who) for who in ("Ann", "Olga"))
    )
    assert {each.number for each in said} == {1, 2}


@pytest.mark.parametrize(
    ("kind", "wish", "why"),
    [
        (CommandKind.FINISH, {"strand_id": "str_x"}, "for one assistant"),
        (CommandKind.STEER, {"strand_id": "str_x"}, "no such assistant"),
        (CommandKind.STEER, {"model": "a/b"}, "a new round"),
        (CommandKind.STEER, {"from_round": 1}, "a new round"),
        (CommandKind.STEER, {"keep": "earlier"}, "stopping a job"),
        (CommandKind.CANCEL, {"keep": "both"}, "stopping a job"),
        (CommandKind.CANCEL, {"keep": "earlier"}, "no earlier result"),
        (CommandKind.STEER, {"releases": ["lck_x"]}, "not fixed any more"),
    ],
)
async def test_a_wish_that_does_not_fit_is_refused_and_not_forgotten(
    services, people, running, kind, wish, why
):
    text = "In French" if kind == CommandKind.STEER else ""
    with pytest.raises(Invalid, match=why):
        await send(services, running, people["Ann"], kind, text, **wish)
    assert await statuses(services, running) == []


async def test_a_revision_of_a_round_under_way_is_an_instruction(services, people, running):
    ann = people["Ann"]
    said = await send(services, running, ann, CommandKind.REVISE, "In French.")
    assert (said.kind, said.round) == (CommandKind.STEER, 1)
    with pytest.raises(Conflict, match="Change its limits below"):
        await send(
            services, running, ann, CommandKind.REVISE, "More.", limits=Limits(budget_usd="3")
        )


async def test_a_word_to_one_assistant_names_it(services, people, running):
    async with services.database.session() as session:
        birch = StrandRow(
            job_id=running,
            role=StrandRole.ASSISTANT,
            title="Birch",
            model="m",
            created_at=services.clock.now(),
        )
        session.add(birch)
    said = await send(
        services, running, people["Ann"], CommandKind.STEER, "Birch Town.", strand_id=birch.id
    )
    assert said.strand_id == birch.id
    async with services.database.session() as session:
        for kind, step in (("strand.read", {"step": 6}), ("strand.returned", {})):
            data = {"strand_id": birch.id, "command_id": said.id} | step
            await services.events.append(session, running, kind, data)
    [shown] = (await services.jobs.detail(running)).commands
    assert [(each.name, each.step) for each in shown.read_by] == [("Birch", 6)]
    assert shown.handed_back == ["Birch"]
