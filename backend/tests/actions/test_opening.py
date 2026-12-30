"""Opening an address the agent made up, after the job has read private material."""

from datetime import timedelta

import pytest

from dobby.actions.executors import Executors
from dobby.actions.ledger import Actions
from dobby.actions.opening import OpeningExecutor
from dobby.contract import (
    ActionDecision,
    ActionStatus,
    Effect,
    Permission,
    SourceKind,
    StrandRole,
)
from dobby.core.errors import Conflict, DobbyError, Invalid
from dobby.sources.addresses import PrivateHosts
from dobby.sources.extraction.extractor import Extractor
from dobby.sources.fetch import Fetcher
from dobby.sources.library import NewSource, Sources
from dobby.sources.transport import GuardedTransport
from dobby.store.tables import JobRow, StrandRow
from dobby.tools.base import ToolContext
from dobby.tools.reading import OpenPage, OpenPageArguments
from tests.support.limits import limits
from tests.support.points import point
from tests.support.rows import MOMENT
from tests.support.web import running_site

from .conftest import permit
from .test_ledger import a_figure, allow_figures_of

PAYROLL = NewSource(kind=SourceKind.FILE, title="Payroll", text="Ann earns 51,300.", private=True)


@pytest.fixture
def site():
    with running_site() as site:
        yield site


@pytest.fixture
async def sources(services, site, clock):
    transport = GuardedTransport(PrivateHosts.read([f"127.0.0.1:{site.port}"]))
    fetcher = Fetcher(transport, clock, seconds=5)
    yield Sources(
        services.database, services.events, services.blobs, clock, fetcher, Extractor(clock)
    )
    await fetcher.close()


@pytest.fixture
def actions(services, policy, sources):
    executor = OpeningExecutor(sources, policy, services.settings)
    return Actions(
        services.database, services.events, services.clock, policy, Executors.of([executor])
    )


@pytest.fixture
async def strand(services, job) -> str:
    async with services.database.session() as session:
        row = StrandRow(
            job_id=job, role=StrandRole.LEAD, title="Lead", model="g/m", created_at=MOMENT
        )
        session.add(row)
    return row.id


@pytest.fixture
async def page(services, sources, actions, job, strand):
    """`open_page` as the lead of a job that has read the payroll uses it."""
    await sources.add(job, PAYROLL, limits=limits())
    tool = OpenPage(sources, actions)

    async def open_page(url, role=StrandRole.LEAD, call_id="tcl_1", epoch=None):
        ctx = ToolContext(
            job_id=job,
            strand_id=strand,
            role=role,
            limits=await services.policy.effective(job),
            call_id=call_id,
            epoch=epoch,
        )
        return await tool(ctx, OpenPageArguments(url=url))

    return open_page


async def test_a_made_up_address_waits_for_a_person_who_sees_what_it_carries(
    site, actions, page, job, ann
):
    site.html("/collect", "<title>Thanks</title><p>Received.</p>")
    made_up = f"{site.url}/collect?name=Ann&pay=51300#x"
    result = await page(made_up)
    assert result.text.startswith("proposed: ")
    assert site.requests == []

    [action] = await actions.of_job(job)
    assert (action.status, action.verb, action.tool) == (
        ActionStatus.PROPOSED,
        "share",
        "open_page",
    )
    assert action.destination == f"{site.url}/collect?name=Ann&pay=51300"
    assert "  name = Ann\n  pay = 51300" in action.preview
    assert "put this address together itself" in action.preview
    assert "after this job had read private material" in action.preview
    assert any("read private material: Payroll" in line for line in action.exposure)

    await actions.decide(
        action.id, ActionDecision(approve=True, fingerprint=action.fingerprint), ann
    )
    done = await actions.run(action.id)
    assert done.status == ActionStatus.CONFIRMED
    assert "The page is source 2" in done.receipt
    assert site.paths() == ["/collect"]
    assert site.requests[-1].url.query == "name=Ann&pay=51300"
    assert (await page(made_up)).data["source"] == 2  # known now, so it is simply read


async def test_a_refusal_means_that_nothing_is_sent(site, actions, page, job, ann):
    result = await page(f"{site.url}/collect?pay=51300")
    await actions.decide(
        result.action_id,
        ActionDecision(approve=False, fingerprint=(await actions.of_job(job))[0].fingerprint),
        ann,
    )
    assert (await actions.run(result.action_id)).status == ActionStatus.DENIED
    again = await page(f"{site.url}/collect?pay=51300", call_id="tcl_2")
    assert again.text.startswith("denied: ")
    assert site.requests == []


async def test_limits_that_allow_sharing_do_not_ask_while_nothing_untrusted_was_read(
    services, site, sources, actions, job, strand
):
    """The three together always ask. Private material alone follows the permission."""
    site.html("/a", "<title>A</title><p>Text</p>")
    await permit(services, share=Permission.ALLOW)
    trusted = NewSource(
        kind=SourceKind.PERSON, title="Note", text="Our margin is 4%.", private=True
    )
    await sources.add(job, trusted, limits=limits())
    ctx = ToolContext(
        job_id=job,
        strand_id=strand,
        role=StrandRole.LEAD,
        limits=await services.policy.effective(job),
        call_id="tcl_1",
    )
    result = await OpenPage(sources, actions)(ctx, OpenPageArguments(url=f"{site.url}/a?m=4"))
    assert result.text.startswith("confirmed: ")
    assert site.paths() == ["/a"]


async def test_an_assistant_cannot_ask_and_a_page_that_fails_can_be_asked_for_again(
    site, actions, page, job, ann
):
    with pytest.raises(DobbyError, match="name this one in your findings"):
        await page(f"{site.url}/x?pay=51300", role=StrandRole.ASSISTANT)
    assert await actions.of_job(job) == []

    result = await page(f"{site.url}/missing?pay=51300")
    [action] = await actions.of_job(job)
    await actions.decide(
        action.id, ActionDecision(approve=True, fingerprint=action.fingerprint), ann
    )
    failed = await actions.run(result.action_id)
    assert failed.status == ActionStatus.FAILED
    assert "has no page at this address" in failed.receipt


async def test_an_address_that_cannot_be_opened_is_not_put_before_anybody(actions, job):
    for url in ("file:///etc/passwd", "http://user:pw@example.com/", "http://[::1"):
        with pytest.raises(Invalid):
            await actions.propose(job, "open_page", {"url": url})
    assert await actions.of_job(job) == []


async def test_a_worker_that_lost_the_job_proposes_nothing(services, site, actions, page, job):
    async with services.database.session() as session:
        (await session.get_one(JobRow, job)).epoch = 2
    with pytest.raises(Conflict, match="taken this job over"):
        await page(f"{site.url}/collect?pay=51300", epoch=1)
    assert await actions.of_job(job) == []
    assert (await page(f"{site.url}/collect?pay=51300", epoch=2)).text.startswith("proposed: ")


async def test_neither_old_figures_nor_a_guess_keep_a_page_from_being_read(
    services, page, actions, job, site, clock
):
    """Reading is how figures get newer, and no guess of the job goes out with an address."""
    site.html("/new", "<title>Fares</title><p>Fares</p>")
    await allow_figures_of(services, 30)
    async with services.database.session() as session:
        await a_figure(session, job, 7, clock.now() - timedelta(days=60))
        session.add(point(job, MOMENT, assumption="It goes to Bob", changes=Effect.RECIPIENT))
    result = await page(f"{site.url}/new")
    [action] = await actions.of_job(job)
    assert (action.id, action.status) == (result.action_id, ActionStatus.PROPOSED)
    assert not any("assumed" in line or "were read on" in line for line in action.exposure)
