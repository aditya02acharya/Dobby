"""Changing who may see a job and approve its actions, after it was created."""

import pytest

from dobby.core.errors import Forbidden, Invalid, NotFound
from dobby.organisation.access import Authority, require_job
from tests.support.company import add_job


async def _may(services, person, job_id: str, authority: Authority = Authority.VIEW) -> bool:
    async with services.database.session() as session:
        try:
            await require_job(session, person, job_id, authority)
        except Forbidden, NotFound:
            return False
        return True


async def test_people_are_named_and_dropped_after_the_job_began(services, people, model):
    ann, vic, pat, pia = (people[name] for name in ("Ann", "Vic", "Pat", "Pia"))
    job = await add_job(services, ann)
    assert not await _may(services, vic, job.id)

    await services.jobs.share(job.id, [vic.id], [pat.id], ann)

    detail = await services.jobs.detail(job.id)
    assert (detail.viewers, detail.approvers) == (["Vic"], ["Pat"])
    assert await _may(services, vic, job.id)
    assert await _may(services, pat, job.id, Authority.APPROVE)
    assert not await _may(services, vic, job.id, Authority.APPROVE)

    await services.jobs.share(job.id, [], [pia.id], ann)

    detail = await services.jobs.detail(job.id)
    assert (detail.viewers, detail.approvers) == ([], ["Pia"])
    assert not await _may(services, vic, job.id)
    assert not await _may(services, pat, job.id)
    assert await _may(services, pia, job.id, Authority.APPROVE)
    told = [e for e in await services.events.read(job_id=job.id) if e.type == "limits.changed"]
    assert [(e.actor, e.data) for e in told] == [("Ann", {"part": "people"})] * 2


async def test_only_the_requester_and_owners_say_who_sees_a_job(services, people, model):
    ann, max_, vic, olga = (people[name] for name in ("Ann", "Max", "Vic", "Olga"))
    job = await add_job(services, ann)
    await services.jobs.share(job.id, [vic.id], [], olga)
    with pytest.raises(Forbidden):
        await services.jobs.share(job.id, [vic.id], [], vic)
    with pytest.raises(NotFound):
        await services.jobs.share(job.id, [max_.id], [], max_)
    assert (await services.jobs.detail(job.id)).viewers == ["Vic"]


async def test_who_cannot_be_named(services, people, model):
    ann, vic = people["Ann"], people["Vic"]
    job = await add_job(services, ann)
    with pytest.raises(Invalid, match="cannot approve"):
        await services.jobs.share(job.id, [], [vic.id], ann)
    with pytest.raises(Invalid, match="no longer here"):
        await services.jobs.share(job.id, ["per_gone"], [], ann)
    await services.jobs.share(job.id, [ann.id, vic.id], [], ann)  # the requester needs no grant
    assert (await services.jobs.detail(job.id)).viewers == ["Vic"]
