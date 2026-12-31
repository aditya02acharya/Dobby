"""The whole engine on real Postgres, with a scripted model behind a real socket."""

from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import pytest
from mock_gateway.model import Model
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway
from pydantic import SecretStr

from dobby.contract import GatewayWrite
from dobby.core.config import Settings
from dobby.services import Services
from tests.support.clock import FakeClock
from tests.support.smtp import MailServer, running_mail_server
from tests.support.web import Site, running_site

from .harness import MODEL, Engine, with_few_checks
from .script import Script


@pytest.fixture
def script() -> Script:
    return Script()


@pytest.fixture
def gateway_url(script: Script) -> Generator[str]:
    def model(name: str, **card) -> Model:
        return Model(name, name, "Follows the script of a test.", script.respond, **card)

    models = [
        model(MODEL),
        model("mock/8k", context_tokens=8_192, max_output_tokens=2_000),
        model("mock/32k", context_tokens=32_768, max_output_tokens=16_000),
        model("mock/200k", context_tokens=200_000, max_output_tokens=16_000),
        model("mock/toolless", tools=False),
        model("mock/priceless", price=None),
        model("mock/responses", wires=("responses",)),
    ]
    with running_gateway(MockSettings(slow_seconds=20), models) as url:
        yield url


@pytest.fixture
async def mail() -> AsyncGenerator[MailServer]:
    async with running_mail_server() as server:
        yield server


@pytest.fixture
def site() -> Generator[Site]:
    with running_site() as site:
        yield site


@pytest.fixture
def sandbox_address(request: pytest.FixtureRequest) -> tuple[str, str]:
    """URL and token. Nothing answers here, unless the test is marked `real_sandbox`."""
    if request.node.get_closest_marker("real_sandbox"):
        return request.getfixturevalue("sandbox_server")
    return "http://127.0.0.1:9", "none"


@pytest.fixture
def settings(
    database_url: str,
    tmp_path: Path,
    gateway_url: str,
    mail: MailServer,
    site: Site,
    sandbox_address: tuple[str, str],
) -> Settings:
    return Settings(
        database_url=SecretStr(database_url),
        blob_dir=tmp_path / "blobs",
        key_file=tmp_path / "keys" / "master.json",
        allowed_private_hosts=[gateway_url.removeprefix("http://"), f"127.0.0.1:{site.port}"],
        searxng_url=gateway_url,
        sandbox_url=sandbox_address[0],
        sandbox_token=SecretStr(sandbox_address[1]),
        smtp_host="127.0.0.1",
        smtp_port=mail.port,
        smtp_from="dobby@example.com",
        smtp_starttls=False,
    )


@pytest.fixture
def product(request: pytest.FixtureRequest, services: Services) -> Services:
    """With every check there is for tests that have a real sandbox."""
    if request.node.get_closest_marker("real_sandbox"):
        return services
    return with_few_checks(services)


@pytest.fixture
async def engine(
    services: Services, product: Services, clock: FakeClock, script: Script, gateway_url: str
) -> AsyncGenerator[Engine]:
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Mock", preset="demo", base_url=f"{gateway_url}/v1")
    gateway = await services.gateways.add(write, owner)
    settings = await services.preferences.get()
    settings.default_model = f"{gateway.id}/{MODEL}"
    # Adding a demonstration gateway may have chosen its own model for this. The script plays both.
    settings.review_model = None
    await services.preferences.put(settings, owner.name)
    engine = Engine(product, clock, script, owner, gateway.id)
    yield engine
    await engine.stop()
