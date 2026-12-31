import asyncio
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from dobby.contract import SearchProvider
from dobby.sandbox.client import SandboxStatus
from dobby.services import build_services
from dobby.store.tables import GatewayRow, WorkerRow
from dobby.system.heartbeat import Heartbeat
from tests.support.rows import MOMENT


@dataclass
class Surroundings:
    """What the worker sees around it."""

    sandbox: SandboxStatus = field(
        default_factory=lambda: SandboxStatus(True, "0 running", "container+landlock")
    )
    looks: int = 0

    async def status(self) -> SandboxStatus:
        self.looks += 1
        return self.sandbox

    async def health(self) -> list[SearchProvider]:
        return [SearchProvider(key="searxng", configured=True, healthy=True)]


@pytest.fixture
def around() -> Surroundings:
    return Surroundings()


@pytest.fixture
def heartbeat(services, around) -> Heartbeat:
    return Heartbeat(services.database, services.clock, around, around)


async def parts(services) -> dict[str, tuple[bool, str]]:
    status = await services.system.read()
    return {part.name: (part.ok, part.detail) for part in status.parts}


async def test_a_fresh_installation_says_what_is_missing(services):
    status = await services.system.read()
    found = await parts(services)
    assert found["Database"] == (True, "")
    assert found["Worker"][0] is False
    assert "Start the worker service" in found["Worker"][1]
    assert "Add one under Models" in found["Gateways"][1]
    assert (status.isolation, status.email_ready, status.search) == ("unknown", False, [])


async def test_a_working_worker_reports_what_it_sees(services, heartbeat):
    await heartbeat.beat()
    status = await services.system.read()
    found = await parts(services)
    assert (found["Worker"][0], found["Sandbox"]) == (True, (True, "0 running"))
    assert (status.isolation, status.isolation_problem) == ("container+landlock", "")
    assert [provider.key for provider in status.search] == ["searxng"]


async def test_reduced_isolation_is_said_plainly(services, heartbeat, around):
    around.sandbox = SandboxStatus(True, "", "container", "Landlock is not enforced.")
    await heartbeat.beat()
    status = await services.system.read()
    assert status.isolation == "container"
    assert status.isolation_problem.startswith("Reduced: programs are held by the container alone.")
    assert status.isolation_problem.endswith("Landlock is not enforced.")


async def test_a_sandbox_that_does_not_answer_is_not_called_safe(services, heartbeat, around):
    around.sandbox = SandboxStatus(False, "The sandbox does not answer.")
    await heartbeat.beat()
    assert (await parts(services))["Sandbox"] == (False, "The sandbox does not answer.")
    status = await services.system.read()
    assert (status.isolation, status.isolation_problem) == ("unknown", "")


async def test_a_sandbox_that_hangs_does_not_silence_the_worker(services, heartbeat, monkeypatch):
    async def hang() -> SandboxStatus:
        await asyncio.sleep(60)
        raise AssertionError

    monkeypatch.setattr("dobby.system.heartbeat._PATIENCE", 0.05)
    monkeypatch.setattr(heartbeat, "_sandbox", SimpleNamespace(status=hang))
    await heartbeat.beat()
    found = await parts(services)
    assert found["Worker"][0]
    assert not found["Sandbox"][0]
    assert "did not answer" in found["Sandbox"][1]


async def test_a_silent_worker_is_noticed_and_when_it_was_last_seen(services, heartbeat, clock):
    await heartbeat.beat()
    clock.advance(30)
    assert (await parts(services))["Worker"][0]
    clock.advance(30)
    ok, detail = (await parts(services))["Worker"]
    assert not ok
    assert "30 December 2026, 09:00 UTC" in detail
    await heartbeat.beat()
    assert (await parts(services))["Worker"][0]


async def test_a_worker_of_another_version_is_named(services, heartbeat):
    await heartbeat.beat()
    async with services.database.session() as session:
        row = await session.scalar(select(WorkerRow))
        row.version = "0.0.1"
    ok, detail = (await parts(services))["Worker"]
    assert not ok
    assert "version 0.0.1" in detail


async def test_it_beats_often_and_looks_around_rarely(heartbeat, around, clock):
    for _ in range(13):
        await heartbeat.beat()
        clock.advance(10)
    assert around.looks == 3


async def test_a_worker_that_stops_leaves_no_trace(services, heartbeat):
    await heartbeat.beat()
    await heartbeat.stop()
    async with services.database.session() as session:
        assert await session.scalar(select(WorkerRow)) is None


async def test_one_working_gateway_is_enough(services):
    def gateway(name: str, status: str, detail: str = "") -> GatewayRow:
        return GatewayRow(
            name=name,
            preset="custom",
            base_url="http://x",
            status=status,
            status_detail=detail,
            created_at=MOMENT,
        )

    async with services.database.session() as session:
        session.add(gateway("One", "error", "The key was refused."))
    assert (await parts(services))["Gateways"] == (False, "One: The key was refused.")
    async with services.database.session() as session:
        session.add(gateway("Two", "ok"))
    assert (await parts(services))["Gateways"] == (True, "One: The key was refused.")


async def test_the_page_answers_without_a_database(services, monkeypatch):
    def broken() -> None:
        raise OSError

    monkeypatch.setattr(services.database, "session", broken)
    found = await parts(services)
    assert found["Database"][0] is False
    assert "db service" in found["Database"][1]


async def test_reading_it_over_http(client):
    answer = await client.get("/system")
    assert answer.status_code == 200
    assert {part["name"] for part in answer.json()["parts"]} == {
        "Database", "Worker", "Gateways", "Sandbox",
    }  # fmt: skip


async def test_the_demonstration_can_send_email(settings, clock):
    demo = {"gateway_preset": "demo", "demo_gateway_url": "http://mock-gateway:9000/v1"}
    services = build_services(settings.model_copy(update=demo), clock)
    try:
        assert (await services.system.read()).email_ready
    finally:
        await services.close()
