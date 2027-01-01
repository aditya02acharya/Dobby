"""Which kept sentences a job may go by, and in which words."""

import pytest
from sqlalchemy import select

from dobby.contract import DeliverableKind, JobStatus, KeptAbout, KeptUsed, KeptWrite
from dobby.core.errors import DobbyError, NotFound
from dobby.store.tables import KeptRow
from tests.support.company import add_job
from tests.support.rows import MOMENT


async def keep(services, person, text: str, **changes):
    return await services.kept.keep(KeptWrite(text=text, **changes), person)


async def for_everybody(services, text: str) -> None:
    async with services.database.session() as session:
        session.add(
            KeptRow(
                person_id=None, by="Olga", text=text, about=KeptAbout.RESULT,
                created_at=MOMENT, updated_at=MOMENT,
            )
        )  # fmt: skip


async def test_triage_reads_everybodys_and_the_askers_own_and_no_others(services, people, clock):
    ann = people["Ann"]
    await keep(services, ann, "Write in Welsh.")
    clock.advance(1)
    await keep(services, ann, "At most one page.", kinds=[DeliverableKind.DOCUMENT])
    await keep(services, people["Max"], "Write in French.")
    await for_everybody(services, "Prices are in euros.")
    job = await add_job(services, ann)
    choices = await services.kept_in_jobs.choices(job.id)
    assert [each.line for each in choices] == [
        "Everybody's: Prices are in euros.",
        "Theirs: Write in Welsh.",
        "Theirs, only for document: At most one page.",
    ]
    nobodys = await add_job(services, ann, requested_by_id=None)
    [line] = await services.kept_in_jobs.choices(nobodys.id)
    assert line.is_everybodys


async def test_a_sentence_for_one_kind_of_work_fits_no_other(services, people):
    ann = people["Ann"]
    await keep(services, ann, "Few words.", kinds=[DeliverableKind.SLIDES])
    job = await add_job(services, ann)
    [choice] = await services.kept_in_jobs.choices(job.id)
    assert choice.fits({DeliverableKind.SLIDES, DeliverableKind.DOCUMENT})
    assert not choice.fits({DeliverableKind.DOCUMENT})


async def test_a_sentence_for_pages_fits_whatever_a_page_can_be(services, people):
    """No new job promises that kind, and nobody should have to keep the sentence again."""
    await keep(services, people["Ann"], "Large buttons.", kinds=[DeliverableKind.INTERACTIVE])
    job = await add_job(services, people["Ann"])
    [choice] = await services.kept_in_jobs.choices(job.id)
    assert choice.fits({DeliverableKind.ANSWER})
    assert choice.fits({DeliverableKind.DOCUMENT})
    assert choice.line == "Theirs, only for a page to use: Large buttons."


async def test_a_result_becomes_a_line_and_a_method_goes_beside_it(services, people):
    ann = people["Ann"]
    result = await keep(services, ann, "Write in Welsh.")
    method = await keep(services, ann, "Compare on the same basis.", about=KeptAbout.METHOD)
    await for_everybody(services, "Prices are in euros.")
    job = await add_job(services, ann)
    choices = await services.kept_in_jobs.choices(job.id)
    async with services.database.session() as session:
        lines = await services.kept_in_jobs.use(session, job, choices, has_brief=True)
    assert KeptUsed(id=result.id, text="Write in Welsh.", by="Ann") in lines
    assert {(each.text, each.by) for each in lines} == {
        ("Write in Welsh.", "Ann"),
        ("Prices are in euros.", ""),
    }
    assert await services.kept_in_jobs.beside(job.id) == ["Compare on the same basis."]
    # The job goes on in the words it was given.
    await services.kept.change(method.id, KeptWrite(text="Other words."), ann)
    assert await services.kept_in_jobs.beside(job.id) == ["Compare on the same basis."]
    async with services.database.session() as session:
        assert None not in (await session.scalars(select(KeptRow.last_used_at))).all()


async def test_what_was_forgotten_while_triage_read_it_is_left_out(services, people):
    ann = people["Ann"]
    kept = await keep(services, ann, "Write in Welsh.")
    job = await add_job(services, ann)
    choices = await services.kept_in_jobs.choices(job.id)
    await services.kept.forget(kept.id, ann)
    async with services.database.session() as session:
        assert await services.kept_in_jobs.use(session, job, choices, has_brief=True) == []


async def test_not_in_this_job_and_still_in_later_ones(services, people):
    ann = people["Ann"]
    kept = await keep(services, ann, "Compare on the same basis.", about=KeptAbout.METHOD)
    job = await add_job(services, ann, status=JobStatus.RUNNING)
    choices = await services.kept_in_jobs.choices(job.id)
    async with services.database.session() as session:
        await services.kept_in_jobs.use(session, job, choices, has_brief=True)
    detail = await services.jobs.detail(job.id, ann)
    assert [each.id for each in detail.kept_used] == [kept.id]
    with pytest.raises(DobbyError):
        await services.kept_in_jobs.drop(job.id, kept.id, people["Max"])
    await services.kept_in_jobs.drop(job.id, kept.id, ann)
    assert await services.kept_in_jobs.beside(job.id) == []
    assert len(await services.kept_in_jobs.choices(job.id)) == 1
    with pytest.raises(NotFound):
        await services.kept_in_jobs.drop(job.id, kept.id, ann)
