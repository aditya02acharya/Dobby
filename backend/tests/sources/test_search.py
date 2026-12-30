import json
from collections.abc import Callable
from datetime import UTC, datetime

import httpx2
import pytest
from mock_gateway.testing import running_gateway

from dobby.core.errors import Invalid, LimitReached
from dobby.sources.addresses import Address, NameNotFound, PrivateHosts
from dobby.sources.fetched import FetchOutcome
from dobby.sources.search.keyed import Brave, Exa, Tavily
from dobby.sources.search.provider import CouldNotSearch, Found, Wanted
from dobby.sources.search.results import SearchHit, SearchStatus
from dobby.sources.search.search import Search
from dobby.sources.search.searxng import SearXNG
from dobby.sources.setup import build_fetcher, build_search
from dobby.sources.transport import GuardedTransport
from dobby.store.tables import GatewayRow, ModelRow
from tests.support.clock import FakeClock
from tests.support.limits import limits


class Scripted:
    """A provider that gives these answers in turn."""

    def __init__(self, key: str, *answers: Found | CouldNotSearch) -> None:
        self.key = key
        self.answers = list(answers)
        self.asked: list[Wanted] = []

    async def search(self, wanted: Wanted) -> Found:
        self.asked.append(wanted)
        answer = self.answers.pop(0)
        if isinstance(answer, CouldNotSearch):
            raise answer
        return answer

    async def probe(self) -> str | None:
        return None

    async def close(self) -> None: ...


def hit(url: str, day: str = "") -> SearchHit:
    date = datetime.fromisoformat(day).replace(tzinfo=UTC) if day else None
    return SearchHit(url, "Title", published_at=date)


def found(*hits: SearchHit) -> Found:
    return Found(hits)


# --- In turn, and honestly ----------------------------------------------------


async def test_a_failing_provider_is_followed_by_the_next(clock):
    first = Scripted("tavily", CouldNotSearch("It did not answer in time."))
    second = Scripted("searxng", found(hit("https://a.example/")))
    result = await Search([first, second], clock).search(" bus   costs ", limits=limits())
    assert (result.status, result.provider, result.query) == (
        SearchStatus.OK,
        "searxng",
        "bus costs",
    )
    assert [(error.provider, error.message) for error in result.errors] == [
        ("tavily", "It did not answer in time.")
    ]


async def test_found_nothing_and_could_not_look_are_told_apart(clock):
    failed = CouldNotSearch("It could not be reached.")
    nobody = await Search([Scripted("a", failed), Scripted("b", failed)], clock).search(
        "x", limits=limits()
    )
    assert nobody.status == SearchStatus.FAILED
    assert "does not mean that nothing exists" in nobody.note
    assert len(nobody.errors) == 2

    one_looked = await Search([Scripted("a", found()), Scripted("b", failed)], clock).search(
        "x", limits=limits()
    )
    assert (one_looked.status, one_looked.provider) == (SearchStatus.EMPTY, "a")
    assert "found nothing" in one_looked.note

    unconfigured = await Search([], clock).search("x", limits=limits())
    assert unconfigured.status == SearchStatus.FAILED
    assert "No search provider is set up" in unconfigured.note


async def test_what_the_limits_rule_out_is_dropped_and_counted(clock):
    """Providers are asked to respect the limits and are not trusted to have done so."""
    provider = Scripted(
        "searxng",
        found(
            hit("https://ok.example/1", "2026-11-01"),
            hit("https://ok.example/1", "2026-11-01"),  # twice
            hit("https://ok.example/2", "2026-12-02"),
            hit("https://ok.example/3", "2026-01-01"),
            hit("https://ok.example/4"),
            hit("https://bad.example/5", "2026-11-01"),
            hit("https://sub.ok.example/6", "2026-11-30"),
        ),
    )
    result = await Search([provider], clock).search(
        "x", limits=limits(as_of="2026-11-30", freshness_days=90, allowed_domains=["ok.example"])
    )
    assert [h.url for h in result.hits] == [
        "https://ok.example/1", "https://ok.example/4", "https://sub.ok.example/6",
    ]  # fmt: skip
    dropped = result.dropped
    assert (dropped.published_later, dropped.too_old, dropped.other_sites) == (1, 1, 1)
    assert result.undated == 1
    assert "1 published after the date" in result.note
    assert "state no date" in result.note
    [wanted] = provider.asked
    assert wanted.sites == ["ok.example"]
    assert wanted.before is not None
    assert wanted.before.date().isoformat() == "2026-11-30"


async def test_when_everything_is_dropped_the_answer_says_that_there_was_something(clock):
    provider = Scripted("searxng", found(hit("https://a.example/", "2026-12-02")))
    result = await Search([provider], clock).search("x", limits=limits(as_of="2026-11-30"))
    assert result.status == SearchStatus.EMPTY
    assert result.note.startswith("Results left out: 1 published after")


async def test_a_job_with_supplied_documents_only_never_searches(clock):
    provider = Scripted("searxng", found())
    search = Search([provider], clock)
    with pytest.raises(LimitReached):
        await search.search("x", limits=limits(source_mode="supplied_only"))
    with pytest.raises(Invalid):
        await search.search("  ", limits=limits())
    assert provider.asked == []


async def test_health_tells_what_is_set_up_and_how_the_latest_search_went(clock):
    tavily = Scripted("tavily", CouldNotSearch("It does not accept the key (401)."))
    search = Search([tavily, Scripted("searxng", found())], clock)

    before = {entry.key: entry for entry in await search.health()}
    assert list(before) == ["tavily", "exa", "brave", "searxng"]
    assert (before["tavily"].configured, before["tavily"].healthy) == (True, None)
    assert (before["exa"].configured, before["exa"].healthy) == (False, None)

    await search.search("x", limits=limits())
    after = {entry.key: entry for entry in await search.health()}
    assert after["tavily"].healthy is False
    assert "key" in after["tavily"].detail
    assert after["searxng"].healthy is True


# --- SearXNG, as the mock gateway plays it ----------------------------------------


@pytest.fixture(scope="module")
def gateway():
    with running_gateway() as url:
        yield url


@pytest.fixture
async def searxng(gateway: str, clock: FakeClock):
    search = Search([SearXNG(httpx2.AsyncClient(trust_env=False), gateway)], clock)
    yield search
    await search.close()


async def test_searxng_finds_pages_with_their_dates(searxng):
    result = await searxng.search("bus fleet audit report", limits=limits())
    assert result.status == SearchStatus.OK
    assert all(h.url.startswith("http") and h.title and h.snippet for h in result.hits)
    assert all(h.published_at and h.published_at.tzinfo for h in result.hits)


async def test_searxng_with_every_engine_blocked_is_a_failure(searxng):
    """It answers 200 with an empty list in both cases."""
    empty = await searxng.search("zebra quantum marmalade", limits=limits())
    assert empty.status == SearchStatus.EMPTY
    blocked = await searxng.search("bus fixture-outage", limits=limits())
    assert blocked.status == SearchStatus.FAILED
    assert "fixture (timeout)" in blocked.note


async def test_searxng_health(searxng, clock):
    [*_, entry] = await searxng.health()
    assert (entry.key, entry.healthy) == ("searxng", True)

    def without_json(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(403)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(without_json))
    refusing = Search([SearXNG(client, "http://searxng:8080/")], clock)
    [*_, entry] = await refusing.health()
    assert entry.healthy is False
    assert "Add json to search.formats" in entry.detail
    result = await refusing.search("x", limits=limits())
    assert "Add json to search.formats" in result.note


# --- Services with a key: the requests and answers of their documentation ------------


WANTED = Wanted(
    "bus costs",
    8,
    datetime(2026, 12, 30, tzinfo=UTC),
    after=datetime(2026, 9, 1, tzinfo=UTC),
    sites=["ok.example"],
)


def service(answer: Callable[[httpx2.Request], httpx2.Response]) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


async def test_each_service_is_asked_in_its_own_way():
    requests: list[httpx2.Request] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        item = {"url": "https://ok.example/a", "title": "A"}
        common = {"content": "text  here", "text": "text here", "description": "text <b>here</b>"}
        dates = {
            "published_date": "Tue, 03 Nov 2026 10:00:00 GMT",
            "publishedDate": "2026-11-03T00:00:00.000Z",
            "page_age": "2026-11-03T00:00:00",
        }
        results = [item | common | dates, {"title": "no address"}]
        return httpx2.Response(200, json={"results": results, "web": {"results": results}})

    for provider in (Tavily, Exa, Brave):
        answer = await provider(service(reply), "the-key").search(WANTED)
        [only] = answer.hits
        assert (only.url, only.snippet) == ("https://ok.example/a", "text here")
        assert only.published_at
        assert only.published_at.date().isoformat() == "2026-11-03"

    tavily, exa, brave = requests
    assert tavily.headers["authorization"] == "Bearer the-key"
    assert exa.headers["x-api-key"] == "the-key"
    assert brave.headers["x-subscription-token"] == "the-key"
    assert json.loads(tavily.content)["start_date"] == "2026-09-01"
    assert json.loads(tavily.content)["include_domains"] == ["ok.example"]
    assert json.loads(exa.content)["startPublishedDate"].startswith("2026-09-01")
    assert dict(brave.url.params)["freshness"] == "2026-09-01to2026-12-30"
    assert dict(brave.url.params)["q"] == "bus costs site:ok.example"


@pytest.mark.parametrize(
    ("status", "reason"), [(401, "key"), (432, "used up"), (429, "too many"), (500, "error")]
)
async def test_a_service_that_refuses_says_why_without_the_key(status: int, reason: str):
    client = service(lambda _: httpx2.Response(status, text="the-key is wrong"))
    with pytest.raises(CouldNotSearch, match=reason) as raised:
        await Tavily(client, "the-key").search(WANTED)
    assert "the-key" not in str(raised.value)


@pytest.mark.parametrize("body", ["<html>", "[]", "null"])
async def test_an_answer_that_is_not_an_answer_is_a_failure(body: str):
    with pytest.raises(CouldNotSearch):
        await Exa(service(lambda _: httpx2.Response(200, text=body)), "k").search(WANTED)


async def test_brave_gets_no_more_of_a_query_than_it_accepts():
    """It refuses more than 400 characters or 50 words with an error, which would look like
    "the search could not be made"."""
    asked: list[str] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        asked.append(dict(request.url.params)["q"])
        return httpx2.Response(200, json={"web": {"results": []}})

    brave = Brave(service(reply), "k")
    many_words = " ".join(f"w{number}" for number in range(70))
    long_words = " ".join(["electrification"] * 30)
    for query in (many_words, long_words):
        await brave.search(Wanted(query, 8, WANTED.now, sites=["ok.example"]))
    await brave.search(WANTED)
    assert asked[0] == " ".join(f"w{number}" for number in range(50))
    assert len(asked[1]) <= 400
    assert asked[1].split() == ["electrification"] * 25
    assert asked[2] == "bus costs site:ok.example"


async def test_searxng_is_told_for_whom_it_searches():
    """Without it, its bot detection logs an error for every search."""
    seen: list[httpx2.Request] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json={"results": []})

    await SearXNG(service(reply), "http://searxng:8080").search(WANTED)
    assert seen[0].headers["x-real-ip"] == "127.0.0.1"
    assert seen[0].headers["x-forwarded-for"] == "127.0.0.1"


async def test_brave_leaves_out_the_results_when_there_are_none():
    answer = await Brave(
        service(lambda _: httpx2.Response(200, json={"type": "search"})), "k"
    ).search(WANTED)
    assert not answer.hits


async def test_a_service_whose_name_cannot_be_looked_up_is_followed_by_the_next(clock):
    """The guarded transport has errors of its own."""

    async def nobody(host: str, port: int) -> list[Address]:
        raise NameNotFound(host)

    guarded = GuardedTransport(PrivateHosts.read([]), resolver=nobody)
    tavily = Tavily(httpx2.AsyncClient(transport=guarded), "k")
    search = Search([tavily, Scripted("searxng", found(hit("https://a.example/")))], clock)
    result = await search.search("x", limits=limits())
    assert result.status == SearchStatus.OK
    assert [error.provider for error in result.errors] == ["tavily"]
    await search.close()


async def test_titles_and_snippets_hide_nothing_and_are_short():
    item = {"url": "https://a.example/", "title": "Bus\u200b\x00 costs", "text": "word " * 5000}
    client = service(lambda _: httpx2.Response(200, json={"results": [item]}))
    [only] = (await Exa(client, "k").search(WANTED)).hits
    assert only.title == "Bus costs"
    assert len(only.snippet) == 1000


# --- The demonstration ------------------------------------------------------------------


async def test_the_invented_web_is_searched_and_read_only_with_its_own_gateway(
    services, settings, clock, gateway
):
    settings = settings.model_copy(update={"demo_gateway_url": gateway})
    search = build_search(settings, clock, services.database, services.preferences)
    before = await search.search("bus fleet audit report", limits=limits())
    assert before.status == SearchStatus.FAILED  # nothing else is set up

    [owner] = await services.people.everyone()
    async with services.database.session() as session:
        row = GatewayRow(name="Demo", preset="demo", base_url=f"{gateway}/v1", is_demo=True,
                         created_at=clock.now())  # fmt: skip
        session.add(row)
        await session.flush()
        session.add(ModelRow(ref="Demo/m", gateway_id=row.id, model_id="m", name="m",
                             refreshed_at=clock.now()))  # fmt: skip
    chosen = (await services.preferences.get()).model_copy(update={"default_model": "Demo/m"})
    await services.preferences.put(chosen, owner.name)
    result = await search.search("bus fleet audit report", limits=limits())
    assert (result.status, result.provider) == (SearchStatus.OK, "demonstration")
    assert await search.health() == await Search([], clock).health()

    fetcher = build_fetcher(settings, clock)
    assert (await fetcher.get(result.hits[0].url, limits=limits())).ok
    elsewhere = await build_fetcher(services.settings, clock).get(
        result.hits[0].url, limits=limits()
    )
    assert elsewhere.outcome == FetchOutcome.PRIVATE_ADDRESS
    await search.close()
    await fetcher.close()
