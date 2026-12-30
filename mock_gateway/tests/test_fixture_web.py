import csv
import io

import httpx2
import pypdf
import pytest
from conftest import Client

from mock_gateway.fixture_web.pages import load_pages
from mock_gateway.settings import Settings
from mock_gateway.testing import running_gateway


def search(client: Client, query: str, **extra: str) -> dict:
    return client.http.get("/search", params={"q": query, "format": "json", **extra}).json()


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in pypdf.PdfReader(io.BytesIO(data)).pages)


def test_every_page_opens_and_says_it_is_a_fixture(client: Client) -> None:
    for page in load_pages():
        response = client.http.get(f"/web/{page.site}/{page.path}")
        assert response.status_code == 200
        is_pdf = page.media_type == "application/pdf"
        text = pdf_text(response.content) if is_pdf else response.text
        assert "Fixture" in text, page.path
        assert "{{" not in text and "$" not in text


def test_the_conflict_and_its_explanation(client: Client) -> None:
    city = client.http.get("/web/city.velmora.example/transport/electric-buses").text
    audit = client.http.get("/web/audit.velmora.example/reports/2026/electric-buses").text
    assert "120 electric buses in service" in city
    assert "104 electric buses in passenger service" in audit
    data = client.http.get("/web/city.velmora.example/data/bus-fleet.csv").text
    latest = [row for row in csv.DictReader(io.StringIO(data)) if row["quarter"] == "2026-Q3"]
    assert sum(int(row["fleet_total"]) for row in latest) == 310
    assert sum(int(row["electric_delivered"]) for row in latest) == 120
    assert sum(int(row["electric_in_passenger_service"]) for row in latest) == 104


def test_search_finds_ranked_results_that_open(client: Client) -> None:
    results = search(client, "Velmora electric bus auditor forecast cost")["results"]
    assert "auditor" in results[0]["title"].lower()
    for result in results:
        assert client.http.get(result["url"]).status_code == 200


def test_nothing_found_and_search_failed_are_different(client: Client) -> None:
    empty = search(client, "recipe for sourdough bread")
    failed = search(client, "electric buses fixture-outage")
    assert empty["results"] == failed["results"] == []
    assert empty["unresponsive_engines"] == []
    assert failed["unresponsive_engines"] == [["fixture", "timeout"]]


def test_site_filter_and_format(client: Client) -> None:
    results = search(client, "electric buses site:university.velmora.example")["results"]
    assert [result["title"][:8] for result in results] == ["Roadside"]
    everything = search(client, "site:audit.velmora.example")["results"]
    assert len(everything) == 2
    assert client.http.get("/search", params={"q": "buses"}).status_code == 403


def test_pages_answer_on_their_own_host_name() -> None:
    with (
        running_gateway(Settings(fixture_url="http://{site}/{path}")) as url,
        httpx2.Client(base_url=url, trust_env=False) as http,
    ):
        found = http.get("/search", params={"q": "electric buses", "format": "json"}).json()
        address = httpx2.URL(found["results"][0]["url"])
        page = http.get(address.path, headers={"Host": address.host})
        assert page.status_code == 200
        assert "Fixture" in page.text


@pytest.mark.parametrize("path", ["/web/city.velmora.example/nowhere", "/web/other.example/x"])
def test_missing_pages(client: Client, path: str) -> None:
    assert client.http.get(path).status_code == 404
