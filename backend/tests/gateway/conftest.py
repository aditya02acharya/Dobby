"""The real client against the mock gateway, over real sockets and with real Postgres."""

from collections.abc import Awaitable, Callable, Generator
from typing import Any

import pytest
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway

from dobby.contract import GatewayWrite, SpendEntry, SpendPurpose
from dobby.gateway.types import ModelCall
from dobby.services import Services
from dobby.store.tables import JobRow
from tests.support.rows import job_row

from .behaviours import extra_models
from .scripted import ScriptedGateway, scripted_gateway

type MakeCall = Callable[..., ModelCall]


@pytest.fixture(scope="session")
def mock_url(tmp_path_factory: pytest.TempPathFactory) -> Generator[str]:
    settings = MockSettings(slow_seconds=5.0, relay_dir=tmp_path_factory.mktemp("relay"))
    with running_gateway(settings, extra_models()) as url:
        yield f"{url}/v1"


@pytest.fixture
async def gateway_id(services: Services, mock_url: str) -> str:
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Mock", preset="demo", base_url=mock_url)
    gateway = await services.gateways.add(write, owner)
    assert gateway.status == "ok", gateway.status_detail
    return gateway.id


@pytest.fixture
async def job(services: Services) -> JobRow:
    async with services.database.session() as session:
        row = job_row(limits={"budget_usd": "10"})
        session.add(row)
    return row


@pytest.fixture
def make_call(gateway_id: str, job: JobRow) -> MakeCall:
    def make(model: str, text: str = "Hello", **changes: Any) -> ModelCall:
        values: dict[str, Any] = {
            "model_ref": f"{gateway_id}/{model}",
            "messages": [{"role": "user", "content": text}],
            "purpose": SpendPurpose.WORK,
            "prompts": (),
            "job_id": job.id,
        }
        return ModelCall(**values | changes)

    return make


@pytest.fixture
def ledger(services: Services, job: JobRow) -> Callable[[], Awaitable[list[SpendEntry]]]:
    async def read() -> list[SpendEntry]:
        return await services.budget.entries(job.id)

    return read


@pytest.fixture
async def gateway(services: Services, job: JobRow) -> ScriptedGateway:
    """One whose bytes the test decides."""
    return await scripted_gateway(services, job.id)
