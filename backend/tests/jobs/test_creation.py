import asyncio
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from dobby.contract import JobCreate, Limits, Permission, Verb
from dobby.core.errors import Conflict, Forbidden, Invalid
from dobby.jobs.creation import title_from
from dobby.store.tables import FileRow, JobRow, ModelRow, RoundRow
from tests.support.company import MODEL, OTHER_MODEL, configure

REQUEST = "Compare the two suppliers."


async def test_a_job_starts_with_what_was_asked_and_nothing_more(services, people, model):
    wanted = JobCreate(request=REQUEST, limits=Limits(budget_usd=Decimal(3)))
    row = await services.jobs.create(wanted, people["Ann"])
    assert (row.model, row.limits, row.status) == (MODEL, {"budget_usd": "3"}, "queued")
    [event] = await services.events.read(job_id=row.id)
    assert (event.type, event.actor) == ("job.created", "Ann")
    async with services.database.session() as session:
        [first] = await session.scalars(select(RoundRow).where(RoundRow.job_id == row.id))
    assert (first.number, first.status, first.by, first.model) == (1, "open", "Ann", MODEL)


async def test_the_same_key_starts_one_job_even_at_the_same_moment(services, people, model):
    wanted = JobCreate(request=REQUEST)
    rows = await asyncio.gather(
        *(services.jobs.create(wanted, people["Ann"], key="k1") for _ in range(5))
    )
    assert len({row.id for row in rows}) == 1
    async with services.database.session() as session:
        assert await session.scalar(select(func.count(JobRow.id))) == 1
    other = await services.jobs.create(wanted, people["Max"], key="k1")
    assert other.id != rows[0].id
    with pytest.raises(Conflict, match="another request"):
        await services.jobs.create(JobCreate(request="Something else."), people["Ann"], key="k1")


async def test_without_a_model_nothing_starts(services, people):
    with pytest.raises(Conflict) as refused:
        await services.jobs.create(JobCreate(request=REQUEST), people["Ann"])
    assert refused.value.code == "model_needed"


async def test_a_model_must_exist_be_switched_on_and_permitted(services, people, model):
    ann, olga = people["Ann"], people["Olga"]
    with pytest.raises(Invalid, match="not offered"):
        await services.jobs.create(JobCreate(request=REQUEST, model="gtw_a/none"), ann)
    await configure(services, olga, organisation={"allowed_models": [MODEL]})
    with pytest.raises(Invalid, match="organisation does not permit"):
        await services.jobs.create(JobCreate(request=REQUEST, model=OTHER_MODEL), ann)
    async with services.database.session() as session:
        (await session.get_one(ModelRow, MODEL)).enabled = False
    with pytest.raises(Invalid, match="switched off"):
        await services.jobs.create(JobCreate(request=REQUEST), ann)


async def test_limits_wider_than_the_organisation_allows_are_refused(services, people, model):
    policy = {"max_job_usd": Decimal(5), "permissions": {Verb.PUBLISH: Permission.DENY}}
    await configure(services, people["Olga"], organisation=policy)
    limits = Limits(budget_usd=Decimal(9), permissions={Verb.PUBLISH: Permission.ASK})
    with pytest.raises(Invalid) as refused:
        await services.jobs.create(JobCreate(request=REQUEST, limits=limits), people["Ann"])
    fields = [problem["field"] for problem in refused.value.detail["problems"]]
    assert fields == ["budget_usd", "permissions.publish"]


async def test_only_files_of_the_person_are_attached(services, people, model):
    file = await services.files.intake("offer.txt", b"Forty euros.", people["Max"].id)
    wanted = JobCreate(request=REQUEST, file_ids=[file.id])
    with pytest.raises(Invalid, match="Attach it again"):
        await services.jobs.create(wanted, people["Ann"])
    row = await services.jobs.create(wanted, people["Max"])
    assert [info.id for info in (await services.jobs.detail(row.id)).files] == [file.id]


async def test_people_are_named_by_id_and_shown_by_name(services, people, model):
    wanted = JobCreate(request=REQUEST, viewers=[people["Vic"].id], approvers=[people["Pat"].id])
    row = await services.jobs.create(wanted, people["Ann"])
    detail = await services.jobs.detail(row.id)
    assert (detail.viewers, detail.approvers) == (["Vic"], ["Pat"])
    with pytest.raises(Invalid, match="Max cannot approve"):
        await services.jobs.create(
            JobCreate(request=REQUEST, approvers=[people["Max"].id]), people["Ann"]
        )
    with pytest.raises(Invalid, match="no longer here"):
        await services.jobs.create(JobCreate(request=REQUEST, viewers=["gone"]), people["Ann"])


async def test_viewers_start_nothing(services, people, model):
    with pytest.raises(Forbidden):
        await services.jobs.create(JobCreate(request=REQUEST), people["Vic"])


def test_a_title_is_the_first_line_cut_between_words():
    assert title_from("\n  Fix the tap\nIt drips.") == "Fix the tap"
    long = title_from("Compare the offers of all suppliers " * 5)
    assert len(long) <= 80
    assert long.endswith("…")


async def test_a_file_that_goes_while_the_job_is_created_is_explained(services, people, model):
    file = await services.files.intake("offer.txt", b"41 euros", people["Ann"].id)
    creation = services.jobs._creation
    insert = creation.insert

    async def file_goes_first(*args, **how):
        async with services.database.session() as session:
            await session.execute(delete(FileRow).where(FileRow.id == file.id))
        return await insert(*args, **how)

    creation.insert = file_goes_first
    with pytest.raises(Invalid, match="no longer there"):
        wanted = JobCreate(request=REQUEST, file_ids=[file.id])
        await services.jobs.create(wanted, people["Ann"])
