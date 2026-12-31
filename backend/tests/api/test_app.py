import asyncio
import json
import re
from dataclasses import replace
from urllib.parse import urlsplit

import httpx2
import pytest
from sqlalchemy import text

from dobby import main
from dobby.core.errors import Conflict
from dobby.main import create_app
from dobby.store.session import Database
from dobby.store.tables import JobGrantRow


@pytest.mark.parametrize("host", ["evil.example", "localhost.evil.example", "", "evil:localhost"])
async def test_an_unknown_host_is_refused(client, host):
    response = await client.get("/settings", headers={"Host": host})
    assert response.status_code == 421
    assert response.json()["error"]["code"] == "unexpected_host"


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Origin": "http://localhost:9999"},  # another service on this machine
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
async def test_another_site_cannot_change_anything(client, headers):
    settings = (await client.get("/settings")).json()
    response = await client.put("/settings", json=settings, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cross_origin"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://localhost"},
        {"Origin": "http://localhost:8080", "Host": "localhost:8080"},
        {"Sec-Fetch-Site": "same-origin"},
    ],
)
async def test_our_own_page_and_programs_can(client, headers):
    settings = (await client.get("/settings")).json()
    assert (await client.put("/settings", json=settings, headers=headers)).status_code == 200


async def test_every_error_has_the_same_shape(app, client):
    @app.get("/api/conflict")
    async def conflict() -> None:
        raise Conflict("It changed. Reload it.", version=3)

    missing = await client.get("/nothing-here")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "not_found")
    assert (await client.get("/conflict")).json() == {
        "error": {
            "code": "conflict",
            "message": "It changed. Reload it.",
            "detail": {"version": 3},
        }
    }


async def test_what_the_database_refuses_is_said_in_words(app, client, services):
    """Somebody was removed after the route had looked, and before it stored."""

    @app.post("/api/late")
    async def late() -> None:
        async with services.database.session() as session:
            session.add(JobGrantRow(job_id="job_x", person_id="per_gone", can_approve=False))

    response = await client.post("/late")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "conflict")
    assert "Reload" in response.json()["error"]["message"]
    assert "per_gone" not in response.text


async def test_a_fault_of_our_own_is_not_blamed_on_somebody_else(app, client, services):
    @app.post("/api/fault")
    async def fault() -> None:
        async with services.database.session() as session:
            await session.execute(text("UPDATE people SET name = NULL"))

    response = await client.post("/fault")
    assert (response.status_code, response.json()["error"]["code"]) == (500, "internal")


async def test_an_invalid_request_names_the_field_and_not_the_value(client):
    response = await client.post(
        "/people", json={"name": "Ben", "role": "member", "passcode": "short"}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["message"].startswith("passcode: ")
    assert "short" not in response.text.replace("shorter", "")

    broken = await client.post(
        "/people", content=b"{", headers={"Content-Type": "application/json"}
    )
    assert broken.status_code == 422
    assert broken.json()["error"]["message"] == "The request is not valid JSON."


async def test_an_unexpected_error_reveals_only_a_reference(services):
    app = create_app(services)

    @app.get("/api/broken")
    async def broken() -> None:
        raise RuntimeError("private detail")

    transport = httpx2.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost") as client:
        response = await client.get("/api/broken")
    assert response.status_code == 500
    assert "private detail" not in response.text
    assert response.json()["error"]["detail"]["reference"].startswith("err_")


async def test_the_connection_outlives_an_unexpected_error(services, monkeypatch, server_url):
    """The server closed it without a word, and the next request over it was lost."""

    async def broken() -> None:
        raise RuntimeError("private detail")

    url = urlsplit(server_url)
    reader, writer = await asyncio.open_connection("127.0.0.1", url.port)

    async def status() -> bytes:
        writer.write(b"GET /api/settings HTTP/1.1\r\nHost: localhost\r\n\r\n")
        async with asyncio.timeout(5):
            head = await reader.readuntil(b"\r\n\r\n")
            [length] = re.findall(rb"content-length: (\d+)", head)
            await reader.readexactly(int(length))
        return head.split()[1]

    with monkeypatch.context() as patched:
        patched.setattr(services.preferences, "get", broken)
        assert await status() == b"500"
    assert await status() == b"200"
    writer.close()


async def test_health_needs_no_sign_in_and_reports_a_lost_database(client, services, monkeypatch):
    assert (await client.get("/health")).json()["ok"] is True

    unreachable = Database("postgresql://nobody@127.0.0.1:1/none")
    monkeypatch.setattr(services.database, "_sessions", unreachable._sessions)
    response = await client.get("/health")
    assert response.status_code == 503
    assert response.json()["ok"] is False

    response = await client.get("/settings")
    assert (response.status_code, response.json()["error"]["code"]) == (503, "unavailable")


async def test_settings_saved_at_the_same_moment_do_not_collide(client):
    settings = (await client.get("/settings")).json()
    saves = [client.put("/settings", json=settings) for _ in range(8)]
    assert {response.status_code for response in await asyncio.gather(*saves)} == {200}


async def test_an_allowed_host_may_be_given_with_its_port(services):
    settings = services.settings.model_copy(update={"allowed_hosts": ["Dobby.example:8080"]})
    transport = httpx2.ASGITransport(app=create_app(replace(services, settings=settings)))
    async with httpx2.AsyncClient(transport=transport, base_url="http://dobby.example") as client:
        assert (await client.get("/api/health")).status_code == 200


async def test_settings_start_visible_and_are_kept(client, services):
    settings = (await client.get("/settings")).json()
    assert settings["organisation"]["max_job_usd"] == "25"
    assert settings["defaults"]["budget_usd"] == "5"
    settings["defaults"]["budget_usd"] = "2.50"
    settings["timezone"] = "Europe/Berlin"
    assert (await client.put("/settings", json=settings)).json() == settings
    assert (await client.get("/settings")).json() == settings
    [event] = await services.events.read()
    assert (event.type, event.actor) == ("settings.changed", "Owner")

    settings["timezone"] = "Berlin"
    refused = await client.put("/settings", json=settings)
    assert refused.status_code == 422
    assert "Europe/London" in refused.json()["error"]["message"]


def test_the_schema_can_be_printed_without_a_database(capsys, monkeypatch, tmp_path):
    monkeypatch.setattr("sys.argv", ["main", "openapi"])
    monkeypatch.setenv("DOBBY_KEY_FILE", str(tmp_path / "key.json"))
    main.main()
    schema = json.loads(capsys.readouterr().out)
    assert {"TraceEvent", "LiveEvent", "ErrorBody"} <= set(schema["components"]["schemas"])
    assert not (tmp_path / "key.json").exists()
