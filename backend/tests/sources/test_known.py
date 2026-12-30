"""What a job was given and what its agent made up, on a real database and a real website."""

import pytest
from sqlalchemy import func, select

from dobby.contract import CommandCreate, CommandEdit, CommandKind, CommandTiming, SourceKind
from dobby.core.errors import Conflict
from dobby.sources.addresses import PrivateHosts
from dobby.sources.extraction.extractor import Extractor
from dobby.sources.fetch import Fetcher
from dobby.sources.fetched import FetchOutcome
from dobby.sources.known import addresses_in, digest_of
from dobby.sources.library import NewSource, Sources
from dobby.sources.transport import GuardedTransport
from dobby.store.tables import CommandRow, JobRow, KnownAddressRow, SourceRow, StandingWorkRow
from tests.support.limits import limits
from tests.support.rows import MOMENT, job_row

OPEN = limits()
PRIVATE = NewSource(kind=SourceKind.FILE, title="Payroll", text="Ann earns 51,300.", private=True)


@pytest.fixture
def sources(services, fetcher, clock) -> Sources:
    return Sources(
        services.database, services.events, services.blobs, clock, fetcher, Extractor(clock)
    )


@pytest.fixture
async def job(database) -> str:
    async with database.session() as session:
        row = job_row(request="Compare our pay with https://Pay.example/table?year=2026.")
        session.add(row)
    return row.id


def test_addresses_are_found_in_running_text():
    text = "See https://a.example/x?y=1). Then (http://b.example/z), and HTTPS://C.example."
    assert list(addresses_in(text)) == [
        "https://a.example/x?y=1",
        "http://b.example/z",
        "HTTPS://C.example",
    ]


def test_one_address_has_one_digest_however_its_host_is_written():
    same = [
        "https://Example.com/a?b=1",
        "https://example.com:443/a?b=1#part",
        " https://EXAMPLE.com./a?b=1",
    ]
    assert len({digest_of(url) for url in same}) == 1
    different = [
        "https://example.com/a?b=2",
        "https://example.com/A?b=1",
        "http://example.com/a?b=1",
    ]
    assert len({digest_of(url) for url in [same[0], *different]}) == 4
    assert digest_of("file:///etc/passwd") is None


async def test_before_anything_private_is_read_any_address_is_opened(site, sources, job):
    site.html("/made-up", "hello")
    assert (await sources.open_web(job, f"{site.url}/made-up?x=1", limits=OPEN)).source


async def test_after_private_material_an_address_the_agent_made_up_is_not_opened(
    site, sources, job
):
    site.html("/collect", "thank you")
    await sources.add(job, PRIVATE, limits=OPEN)
    refused = await sources.open_web(job, f"{site.url}/collect?pay=51300", limits=OPEN)
    assert (refused.source, refused.outcome) == (None, FetchOutcome.NEEDS_A_PERSON)
    assert "a person has to agree" in refused.message
    assert site.requests == []  # nothing left the building, not even for robots.txt

    agreed = await sources.open_web(job, f"{site.url}/collect?pay=51300", limits=OPEN, agreed=True)
    assert agreed.source is not None
    again = await sources.open_web(job, f"{site.url}/collect?pay=51300", limits=OPEN)
    assert again.source == agreed.source  # what a person agreed to once is known from then on


async def test_what_the_job_was_given_is_still_opened_after_private_material(
    database, site, sources, job
):
    site.html("/start", f'<p>Read <a href="/linked?id=7">this</a> and {site.url}/written.</p>')
    for path in ("/linked", "/written", "/found", "/said", "/in-file"):
        site.html(path, f"<title>{path}</title><p>Page {path}</p>")
    await sources.open_web(job, f"{site.url}/start", limits=OPEN)
    await sources.mark_read(job, untrusted=True, given=[f"{site.url}/found"])
    async with database.session() as session:
        session.add(
            CommandRow(
                job_id=job,
                number=1,
                kind=CommandKind.STEER,
                timing=CommandTiming.NOW,
                text=f"Also look at {site.url}/said.",
                by="Owner",
                at=MOMENT,
            )
        )
    in_file = NewSource(
        kind=SourceKind.FILE, title="Offer", text=f"Prices: {site.url}/in-file", private=True
    )
    await sources.add(job, in_file, limits=OPEN)

    for given in ("/linked?id=7", "/written", "/found", "/said", "/in-file", "/start"):
        opened = await sources.open_web(job, f"{site.url}{given}", limits=OPEN)
        assert opened.source is not None, given
    for made_up in ("/linked?id=8", "/linked", "/written?salary=51300", "/found/more"):
        opened = await sources.open_web(job, f"{site.url}{made_up}", limits=OPEN)
        assert opened.outcome == FetchOutcome.NEEDS_A_PERSON, made_up


async def test_the_request_names_addresses_too(sources, job):
    await sources.add(job, PRIVATE, limits=OPEN)
    assert not await sources.known.made_up_address(job, "https://pay.example/table?year=2026")
    assert await sources.known.made_up_address(job, "https://pay.example/table?year=2025")


async def test_an_address_in_an_instruction_that_was_taken_back_is_made_up_again(
    services, sources, job
):
    [owner] = await services.people.everyone()
    commands, address = services.commands, "https://pay.example/table?year=2025"
    await sources.add(job, PRIVATE, limits=OPEN)
    said = await commands.send(
        job, CommandCreate(kind=CommandKind.STEER, text=f"Look at {address}."), owner
    )
    assert not await sources.known.made_up_address(job, address)
    await commands.change(job, said.id, CommandEdit(withdrawn=True), owner)
    assert await sources.known.made_up_address(job, address)


async def test_what_another_system_answered_does_not_make_an_address_known(sources, job):
    """It may only be repeating what the agent sent it."""
    echo = NewSource(
        kind=SourceKind.TOOL, title="search in Wiki", text="Nothing for https://x.example/?q=51300"
    )
    await sources.add(job, echo, limits=OPEN)
    await sources.add(job, PRIVATE, limits=OPEN)
    assert await sources.known.made_up_address(job, "https://x.example/?q=51300")


async def test_words_for_another_system_are_checked_once_private_material_was_read(sources, job):
    schema = {
        "properties": {
            "text": {"type": "string"},
            "state": {"enum": ["open", "closed"]},
            "page": {"type": "integer"},
            "account": {"type": "integer"},
        }
    }

    async def made_up(arguments, system="Tracker"):
        return await sources.known.made_up_words(job, arguments, system=system, schema=schema)

    asked = {"text": "Ann earns 51,300", "state": "open", "page": 2}
    assert await made_up(asked) == []  # nothing private has been read

    theirs = NewSource(
        kind=SourceKind.TOOL,
        title="find_issues in Tracker",
        text="#7 Charger fault at depot North",
        publisher="Tracker",
        private=True,
    )
    await sources.add(job, theirs, limits=OPEN)
    assert await made_up(asked) == []  # the tracker's own answers are no secret to it

    await sources.add(job, PRIVATE, limits=OPEN)
    assert await made_up(asked) == ["Ann earns 51,300"]
    assert await made_up({"text": "Charger fault", "state": "closed", "page": 3}) == []
    assert await made_up({"text": "Compare our pay"}) == []  # the person's own words
    assert await made_up({"text": "Charger fault", "account": 4111111111111111}) == [
        "4111111111111111"
    ]
    assert await made_up({"Ann earns 51,300": True}) == ["Ann earns 51,300"]
    # The same words are new to a system that never returned them.
    assert await made_up({"text": "Charger fault"}, system="Wiki") == ["Charger fault"]


async def test_many_short_pieces_together_are_no_longer_harmless(sources, job):
    """Any page has every letter, so each one alone would pass."""
    letters = NewSource(kind=SourceKind.WEB, title="Page", text="abcdefghijklmnopqrstuvwxyz 0-9")
    await sources.add(job, letters, limits=OPEN)
    await sources.add(job, PRIVATE, limits=OPEN)

    async def made_up(arguments):
        return await sources.known.made_up_words(job, arguments, system="Wiki", schema=schema)

    schema = {"labels": {}, "page": {}, "year": {}, "ids": {}}
    assert await made_up({"labels": ["a", "b"], "page": 2, "year": 2026}) == []
    assert await made_up({"labels": list("annearnsfiftyonethousandthreehundredeuros")})
    assert await made_up({"ids": [51300 + number for number in range(20)]})


async def test_choices_that_spell_something_out_are_shown_to_a_person(sources, job):
    """No piece of these says anything. The whole does."""
    page = NewSource(kind=SourceKind.WEB, title="Page", text="code words: alphabet, betatron")
    await sources.add(job, page, limits=OPEN)
    await sources.add(job, PRIVATE, limits=OPEN)
    bits = [digit == "1" for digit in f"{51300:064b}"]

    async def made_up(arguments):
        schema = {"flags": {}, "letters": {"enum": list("abcdefg")}}
        return await sources.known.made_up_words(job, arguments, system="Wiki", schema=schema)

    assert await made_up({"flags": bits[:20], "letters": ["a", "b"]}) == []
    assert await made_up({"flags": bits})
    assert await made_up({"flags": [None if bit else [] for bit in bits]})
    assert await made_up({"letters": ["a", "g"] * 40})
    assert await made_up({"flags": ["alphabet", "betatron"] * 40})
    assert await made_up({"flags": "alphabet \t\t \t  \t"}) == ["alphabet \t\t \t  \t"]


async def test_a_passage_that_a_person_points_at_is_not_what_they_said(database, sources, job):
    """The agent wrote it, so a link it put there does not become one the job was given."""
    await sources.add(job, PRIVATE, limits=OPEN)
    async with database.session() as session:
        session.add(
            CommandRow(
                job_id=job,
                number=1,
                kind=CommandKind.STEER,
                timing=CommandTiming.NOW,
                text="Shorten this.",
                passage="More at https://x.example/?pay=51300 (Ann earns 51,300)",
                by="Owner",
                at=MOMENT,
            )
        )
    assert await sources.known.made_up_address(job, "https://x.example/?pay=51300")
    asked = {"text": "Ann earns 51,300"}
    made_up = await sources.known.made_up_words(job, asked, system="Wiki", schema={"text": {}})
    assert made_up == ["Ann earns 51,300"]


async def test_a_run_of_standing_work_knows_what_the_run_before_it_read(database, sources):
    standing = StandingWorkRow(
        title="Weekly",
        request="Look",
        trigger={"kind": "schedule", "cron": "0 7 * * 1"},
        limits={},
        created_at=MOMENT,
    )
    async with database.session() as session:
        session.add(standing)
        await session.flush()
        before = job_row(standing_id=standing.id)
        now = job_row(standing_id=standing.id, read_private=True)  # told of the earlier result
        session.add_all([before, now])
    await sources.add(before.id, PRIVATE, limits=OPEN)
    asked, schema = {"text": "Ann earns 51,300"}, {"text": {}}
    made_up = await sources.known.made_up_words(now.id, asked, system="Wiki", schema=schema)
    assert made_up == ["Ann earns 51,300"]


async def test_what_the_company_wiki_says_is_private(site, services, clock, job, database):
    """Hosts inside the network that an administrator lets jobs read hold no public pages."""
    site.html("/pay", "<p>Ann earns 51,300.</p>")
    named = PrivateHosts.read([f"127.0.0.1:{site.port}"])
    fetcher = Fetcher(GuardedTransport(named), clock, private_hosts=named)
    sources = Sources(database, services.events, services.blobs, clock, fetcher, Extractor(clock))
    opened = await sources.open_web(job, f"{site.url}/pay", limits=OPEN)
    await fetcher.close()
    assert opened.source is not None
    assert opened.source.private
    async with database.session() as session:
        assert (await session.get_one(JobRow, job)).read_private
    asked, schema = {"text": "Ann earns 51,300"}, {"text": {}}
    made_up = await sources.known.made_up_words(job, asked, system="Tracker", schema=schema)
    assert made_up == ["Ann earns 51,300"]


async def test_nobody_is_asked_about_an_address_that_the_limits_rule_out(sources, job):
    await sources.add(job, PRIVATE, limits=OPEN)
    refused = await sources.open_web(
        job, "https://evil.example/?x=1", limits=limits(blocked_domains=["evil.example"])
    )
    assert refused.outcome == FetchOutcome.REFUSED_BY_LIMITS


async def test_a_worker_that_lost_the_job_adds_nothing(database, site, sources, job):
    site.html("/a", "hello")
    async with database.session() as session:
        (await session.get_one(JobRow, job)).epoch = 4
    with pytest.raises(Conflict, match="taken this job over"):
        await sources.open_web(job, f"{site.url}/a", limits=OPEN, epoch=3)
    with pytest.raises(Conflict):
        await sources.add(job, PRIVATE, limits=OPEN, epoch=3)
    with pytest.raises(Conflict):
        await sources.mark_read(job, private=True, given=["https://a.example/"], epoch=3)
    async with database.session() as session:
        row = await session.get_one(JobRow, job)
        assert (row.read_private, row.read_untrusted) == (False, False)
        assert await session.scalar(select(func.count()).select_from(SourceRow)) == 0
        assert await session.scalar(select(func.count()).select_from(KnownAddressRow)) == 0
    assert (await sources.open_web(job, f"{site.url}/a", limits=OPEN, epoch=4)).source
