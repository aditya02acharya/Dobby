"""The sources of a job, on a real database and a real website."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from starlette.responses import Response

from dobby.contract import SourceKind
from dobby.core.canonical import sha256
from dobby.core.errors import Invalid, LimitReached, NotFound
from dobby.sources.extraction.extractor import Extractor
from dobby.sources.fetched import FetchOutcome
from dobby.sources.library import NewSource, Sources
from dobby.sources.outline import Section
from dobby.sources.window import Window
from dobby.store.tables import EventRow, JobRow, SourceRow
from tests.support import documents
from tests.support.limits import limits
from tests.support.rows import job_file, job_row

ARTICLE = """<title>{title}</title><meta property="article:published_time"
content="{date}">
<h1>Costs</h1><p>The bill is 9 million euros higher.</p><h2>Reasons</h2><p>Chargers cost more.</p>
"""


@pytest.fixture
def sources(services, fetcher, clock) -> Sources:
    return Sources(
        services.database, services.events, services.blobs, clock, fetcher, Extractor(clock)
    )


@pytest.fixture
async def job(database) -> str:
    async with database.session() as session:
        row = job_row()
        session.add(row)
    return row.id


async def marks(database, job_id: str) -> tuple[bool, bool]:
    async with database.session() as session:
        row = await session.get_one(JobRow, job_id)
        return row.read_private, row.read_untrusted


def article(title: str = "Bus costs", date: str = "2026-11-08") -> str:
    return ARTICLE.format(title=title, date=date)


def note(text: str, kind: SourceKind = SourceKind.TOOL, **others: Any) -> NewSource:
    return NewSource(kind=kind, title="Note", text=text, **others)


# --- Opening pages --------------------------------------------------------------


async def test_a_page_becomes_a_numbered_source_that_can_be_read_again(
    database, site, sources, job
):
    site.html("/costs", article())
    opened = await sources.open_web(job, f"{site.url}/costs", limits=limits())
    source = opened.source
    assert source is not None
    assert opened.new
    assert (source.number, source.kind, source.title) == (1, "web", "Bus costs")
    assert (source.url, source.publisher) == (f"{site.url}/costs", "127.0.0.1")
    assert source.published_at == datetime(2026, 11, 8, tzinfo=UTC)
    assert await marks(database, job) == (False, True)

    site.html("/costs", "changed afterwards")
    text = await sources.text(source.id)
    assert "The bill is 9 million euros higher." in text
    async with database.session() as session:
        [event] = await session.scalars(select(EventRow).where(EventRow.type == "source.added"))
        row = await session.get_one(SourceRow, source.id)
    assert (event.job_id, event.data["number"]) == (job, 1)
    assert row.sha256 == source.sha256 == sha256(article().encode())  # the page as it was


async def test_the_same_page_is_one_source_and_equal_words_elsewhere_are_not(site, sources, job):
    site.html("/a", article())
    site.html("/b", article(title="Another paper"))
    first = await sources.open_web(job, f"{site.url}/a", limits=limits())
    again = await sources.open_web(job, f"{site.url}/a?from=search", limits=limits())
    other = await sources.open_web(job, f"{site.url}/b", limits=limits())
    assert again.source == first.source
    assert not again.new
    assert other.source is not None
    assert other.source.number == 2


async def test_a_page_that_cannot_be_opened_adds_nothing(database, site, sources, job):
    site.pages["/scan.pdf"] = Response(documents.scanned("", ""), media_type="application/pdf")
    missing = await sources.open_web(job, f"{site.url}/none", limits=limits())
    assert (missing.source, missing.outcome) == (None, FetchOutcome.NOT_FOUND)
    scan = await sources.open_web(job, f"{site.url}/scan.pdf", limits=limits())
    assert (scan.source, scan.outcome) == (None, FetchOutcome.UNSUPPORTED)
    assert "scan" in scan.message
    inside = await sources.open_web(job, "http://169.254.169.254/", limits=limits())
    assert inside.outcome == FetchOutcome.PRIVATE_ADDRESS
    async with database.session() as session:
        assert not (await session.scalars(select(SourceRow))).all()


async def test_dates_outside_the_limits_are_refused_and_unknown_ones_are_pointed_out(
    site, sources, job
):
    site.html("/later", article(date="2026-12-02"))
    site.html("/old", article(date="2025-01-01"))
    site.html("/undated", "<p>The bill is higher.</p>")
    strict = limits(as_of="2026-11-30", freshness_days=100)
    later = await sources.open_web(job, f"{site.url}/later", limits=strict)
    assert (later.source, later.outcome) == (None, FetchOutcome.REFUSED_BY_LIMITS)
    assert "02 December 2026, after 30 November 2026" in later.message
    old = await sources.open_web(job, f"{site.url}/old", limits=strict)
    assert old.source is None
    assert "nothing from before" in old.message
    undated = await sources.open_web(job, f"{site.url}/undated", limits=strict)
    assert undated.source is not None
    assert "states no date of publication" in undated.message
    assert (await sources.open_web(job, f"{site.url}/undated", limits=limits())).message == ""


async def test_a_page_changed_after_the_date_is_pointed_out(site, sources, job):
    """It was published in time, though what it says now may not have been known then."""
    changed = '<meta property="article:modified_time" content="2026-12-05">'
    site.html("/a", changed + article(date="2026-11-08"))
    opened = await sources.open_web(job, f"{site.url}/a", limits=limits(as_of="2026-11-30"))
    assert opened.source is not None
    assert "changed on 05 December 2026, after the date" in opened.message


def test_a_day_without_a_time_is_not_too_old_until_it_is_over():
    now = datetime(2026, 12, 30, 15, tzinfo=UTC)
    window = Window.of(limits(freshness_days=1), now)
    assert not window.is_too_old(datetime(2026, 12, 29, tzinfo=UTC))
    assert window.is_too_old(datetime(2026, 12, 29, 9, tzinfo=UTC))
    assert window.is_too_old(datetime(2026, 12, 28, tzinfo=UTC))


# --- Adding other things ----------------------------------------------------------


async def test_numbers_are_unique_and_complete_when_many_are_added_at_once(sources, job):
    added = await asyncio.gather(
        *(sources.add(job, note(f"answer {i % 15}"), limits=limits()) for i in range(30))
    )
    assert sorted({source.number for source in added}) == list(range(1, 16))
    assert len({source.id for source in added}) == 15


async def test_supplied_documents_only_holds_for_every_way_in(sources, job, site):
    only = limits(source_mode="supplied_only")
    with pytest.raises(LimitReached):
        await sources.add(job, note("from a connected system"), limits=only)
    opened = await sources.open_web(job, site.url, limits=only)
    assert opened.outcome == FetchOutcome.REFUSED_BY_LIMITS
    said = await sources.add(job, note("We chose Tuesday", kind=SourceKind.PERSON), limits=only)
    assert said.number == 1


async def test_a_tool_result_from_after_the_date_is_refused(sources, job):
    late = note("x", published_at=datetime(2026, 12, 2, tzinfo=UTC))
    with pytest.raises(LimitReached):
        await sources.add(job, late, limits=limits(as_of="2026-12-01"))
    with pytest.raises(Invalid):
        await sources.add(job, note(" \n"), limits=limits())
    with pytest.raises(NotFound):
        await sources.add("job_none", note("x"), limits=limits())


async def test_exposure_is_remembered_for_good(database, sources, job):
    assert await marks(database, job) == (False, False)
    await sources.add(job, note("said", kind=SourceKind.PERSON), limits=limits())
    assert await marks(database, job) == (False, False)
    await sources.mark_read(job, untrusted=True)
    assert await marks(database, job) == (False, True)
    await sources.add(job, note("salaries", private=True), limits=limits())
    await sources.mark_read(job)
    assert await marks(database, job) == (True, True)


# --- Files --------------------------------------------------------------------------


async def attach(database, job_id: str, file_id: str) -> None:
    async with database.session() as session:
        session.add(job_file(job_id, file_id))


async def test_a_file_of_the_job_becomes_a_private_source(database, services, sources, job):
    file = await services.files.intake("offer.docx", documents.word())
    with pytest.raises(NotFound):  # it belongs to no job, or to another one
        await sources.add_file(job, file.id)
    await attach(database, job, file.id)
    opened = await sources.add_file(job, file.id)
    source = opened.source
    assert source is not None
    assert (source.kind, source.title, source.author) == ("file", "Offer", "Mira Sand")
    assert (source.private, source.file_id, source.sha256) == (True, file.id, file.sha256)
    assert await marks(database, job) == (True, True)
    assert not (await sources.add_file(job, file.id)).new
    late = await sources.add_file(job, file.id, limits=limits(as_of="2026-10-01"))
    assert late.source == source
    assert "after the date" in late.message


async def test_a_file_without_text_is_explained_and_not_added(database, services, sources, job):
    file = await services.files.intake("scan.pdf", documents.scanned("", ""))
    await attach(database, job, file.id)
    opened = await sources.add_file(job, file.id)
    assert (opened.source, opened.message) == (None, file.note)
    assert "scans, so their words cannot be quoted" in opened.message


# --- Reading ----------------------------------------------------------------------------

TEXT = "Intro words.\n\nCosts\nThe bill is €9 million.\n\nReasons\nChargers cost more than planned."
OUTLINE = [Section(start=14, label="Costs"), Section(start=TEXT.index("Reasons"), label="Reasons")]


@pytest.fixture
async def report(sources, job) -> int:
    source = await sources.add(job, note(TEXT, outline=OUTLINE), limits=limits())
    return source.number


async def test_reading_in_pieces_gives_the_whole_text(sources, job, report):
    pieces, start = [], 0
    while True:
        piece = await sources.read(job, report, start=start, length=20)
        assert len(piece.text) <= 20
        assert TEXT[piece.start : piece.end] == piece.text
        pieces.append(piece.text)
        if not piece.more:
            break
        start = piece.end
    assert "".join(pieces) == TEXT
    assert all(piece[-1].isspace() for piece in pieces[:-1])  # never in the middle of a word


async def test_a_section_is_read_by_name(sources, job, report):
    piece = await sources.read(job, report, section="costs")
    assert piece.text == "Costs\nThe bill is €9 million.\n\n"
    assert (piece.section, piece.sections, piece.more) == ("Costs", ["Costs", "Reasons"], True)
    rest = await sources.read(job, report, section="Costs", start=20)
    assert rest.text == TEXT[20 : OUTLINE[1].start]
    with pytest.raises(NotFound, match="Its parts: Costs; Reasons"):
        await sources.read(job, report, section="Prices")
    with pytest.raises(Invalid, match="ends at character"):
        await sources.read(job, report, start=10_000)
    with pytest.raises(NotFound, match="no source 7"):
        await sources.read(job, 7)


async def test_finding_words_whatever_their_spacing_and_case(sources, job, report):
    [passage] = await sources.find(job, report, "the BILL\n is")
    assert (passage.text, passage.section, passage.exact) == ("The bill is", "Costs", True)
    assert TEXT[passage.start : passage.end] == passage.text
    assert (passage.before[-6:], passage.after[:11]) == ("Costs\n", " €9 million")


async def test_a_text_made_to_keep_the_search_busy_does_not(sources, job):
    source = await sources.add(job, note("a " * 500_000), limits=limits())
    async with asyncio.timeout(10):
        assert not await sources.find(job, source.number, "a " * 3000 + "b")


async def test_words_in_another_order_are_found_but_marked(sources, job, report):
    [passage] = await sources.find(job, report, "chargers planned cost")
    assert (passage.text, passage.exact) == ("Chargers cost more than planned.", False)
    assert await sources.find(job, report, "nothing like that") == []
    assert await sources.find(job, report, " ") == []


async def test_quotation_marks_and_dashes_are_alike(sources, job):
    source = await sources.add(job, note("It’s “ready” – almost"), limits=limits())
    [passage] = await sources.find(job, source.number, 'it\'s "ready" - almost')
    assert passage.exact
