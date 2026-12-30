import time

import pytest
from starlette.responses import Response

from dobby.sources.extraction.extractor import Extractor
from dobby.sources.pages import Pages, PageUnavailable, describe, steady
from tests.support.limits import limits


@pytest.fixture
def pages(services, fetcher, clock) -> Pages:
    return Pages(fetcher, Extractor(clock), services.blobs)


def page(price: str, clock: str, views: int, extra: str = "") -> str:
    return f"""<title>Fares</title><script>token = "{views}"</script>
    <h1>Bus fares</h1><p>Last updated: {clock}</p><p>A single ticket costs {price} euros.</p>
    {extra}<p>Seen by many: {views:,} views. Refreshed {views} minutes ago.</p>
    <p>Children travel free of charge.</p>"""


async def test_clocks_and_counters_are_not_a_change_and_a_price_is(site, pages):
    site.html("/fares", page("2.40", "3 November 2026, 10:15", 1200))
    first = await pages.fingerprint(f"{site.url}/fares", limits=limits())
    site.html("/fares", page("2.40", "4 November 2026, 9:01", 1377))
    assert await pages.fingerprint(f"{site.url}/fares", limits=limits()) == first
    assert await pages.changes(first, first) == ""

    extra = "<p>Night buses start in March.</p>"
    site.html("/fares", page("2.60", "5 November 2026, 9:02", 1400, extra))
    second = await pages.fingerprint(f"{site.url}/fares", limits=limits())
    assert second != first
    assert await pages.changes(first, second) == (
        "“A single ticket costs 2.40 euros.” became “A single ticket costs 2.60 euros.”. "
        "New: “Night buses start in March.”."
    )


async def test_a_page_that_cannot_be_read_is_not_a_change(site, pages):
    site.pages["/fares"] = Response("maintenance", 503)
    with pytest.raises(PageUnavailable) as raised:
        await pages.fingerprint(f"{site.url}/fares", limits=limits())
    assert raised.value.detail["outcome"] == "unreachable"
    site.html("/fares", "<script>app()</script>")
    with pytest.raises(PageUnavailable):
        await pages.fingerprint(f"{site.url}/fares", limits=limits())


async def test_an_earlier_text_that_is_gone_is_admitted(site, services, pages):
    site.html("/fares", page("2.40", "today", 1))
    now = await pages.fingerprint(f"{site.url}/fares", limits=limits())
    assert "no longer stored" in await pages.changes("0" * 64, now)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Checked 5 minutes ago", "Checked 2 hours ago"),
        ("Open now 10:15:07 UTC", "Open now 11:16:00 UTC"),
        ("News\n1.2K views", "News\n3K views"),
        ("Updated on Tuesday, 3 November 2026", "Updated on Wednesday, 4 November 2026"),
        ("Session 4f9a2c1b77e04d53a1", "Session 9f9a2c1b77e04d53a2"),
        ("id-3f2a9c1e-0b7d-4c55-9e21-aa10b2c3d4e5", "id-4f2a9c1e-0b7d-4c55-9e21-aa10b2c3d4e6"),
        ("A  B", "A B\n\n"),
    ],
)
def test_noise(before: str, after: str):
    assert steady(before) == steady(after)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("Closes on 3 November 2026", "Closes on 4 November 2026"),
        ("Price 10 euros", "Price 11 euros"),
        ("Room 12", "Room 14"),
        ("5 comments were rejected", "None were rejected"),
        ("Call 0123456789", "Call 0123456780"),
    ],
)
def test_not_noise(before: str, after: str):
    assert steady(before) != steady(after)


def test_many_changes_are_counted_and_long_ones_shortened():
    many = describe("same", "same\n" + "\n".join(f"line {i}" for i in range(9)))
    assert many.count("New:") == 5
    assert many.endswith("There are 4 more changes.")
    long = "word " * 200
    change = describe(long + "old end", long + "new end")
    assert "old end”" in change
    assert "new end”" in change
    assert len(change) < 400
    assert describe("a\nb", "a") == "Gone: “b”."


@pytest.mark.parametrize(
    "piece", ["1.1", "a-", "0-", "1 ", " ", "updated ", "a few ", "11:11", "1"]
)
def test_a_line_made_to_keep_us_busy_does_not(piece: str):
    """Each of these took longer the square of its length."""
    started = time.monotonic()
    steady("1" + piece * 100_000 + "x")
    assert time.monotonic() - started < 5


def test_a_change_far_down_a_long_page_is_found():
    lines = [f"line {i}" for i in range(20_000)]
    changed = [*lines[:15_000], "news", *lines[15_000:]]
    assert describe("\n".join(lines), "\n".join(changed)) == "New: “news”."
    other = "\n".join(f"other {i}" for i in range(20_000))
    assert describe("\n".join(lines), other) == (
        "The page changed in many places. It has 20,000 lines now and had 20,000."
    )
