import asyncio
from decimal import Decimal

import pytest
from pydantic import SecretStr
from sqlalchemy import select, text

from dobby.contract import GatewayWrite, Limits, ModelEdit, Person, Provenance, SpendPurpose
from dobby.core.config import Settings
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.gateway.cards import ListedModel
from dobby.gateway.environment import EnvironmentGateways
from dobby.gateway.errors import ModelNotAllowed
from dobby.gateway.facts import Field
from dobby.gateway.gateways import Gateways
from dobby.gateway.plan import make_plan
from dobby.gateway.request import write_request
from dobby.gateway.types import ModelCall
from dobby.services import Services
from dobby.store.tables import GatewayRow
from tests.support.clock import FakeClock

from .conftest import MakeCall

KEY = "sk-a-long-secret-key-1234"


@pytest.fixture
async def owner(services: Services) -> Person:
    return (await services.people.everyone())[0]


def write(url: str, **changes: object) -> GatewayWrite:
    values = {"name": "Mock", "preset": "demo", "base_url": url, "api_key": KEY}
    return GatewayWrite.model_validate(values | changes)


async def test_a_key_is_sealed_and_only_hinted_at(
    services: Services, owner: Person, mock_url: str
) -> None:
    gateway = await services.gateways.add(write(f"{mock_url}/chat/completions"), owner)
    assert (gateway.base_url, gateway.status, gateway.key_hint) == (mock_url, "ok", "1234")
    assert gateway.model_count > 20
    async with services.database.session() as session:
        stored = (await session.execute(text("select gateways::text from gateways"))).scalar_one()
        events = (
            await session.execute(text("select string_agg(data::text, '') from events"))
        ).scalar_one()
    assert KEY not in stored
    assert KEY not in events
    assert (await services.gateways.connection(gateway.id)).key == KEY
    assert KEY not in repr(await services.gateways.connection(gateway.id))


async def test_a_key_stays_unless_the_address_moves_to_another_server(
    services: Services, owner: Person, mock_url: str
) -> None:
    gateway = await services.gateways.add(write(mock_url), owner)
    keep = write(mock_url, name="Renamed", api_key=None)
    changed = await services.gateways.change(gateway.id, keep, owner)
    assert (changed.name, changed.key_hint) == ("Renamed", "1234")
    with pytest.raises(Invalid, match="key again"):
        await services.gateways.change(
            gateway.id, write("https://evil.example", api_key=None), owner
        )
    assert (await services.gateways.get(gateway.id)).base_url == mock_url
    removed = await services.gateways.change(gateway.id, write(mock_url, api_key=""), owner)
    assert removed.key_hint == ""


async def test_problems_are_shown_and_not_raised(
    services: Services, owner: Person, mock_url: str
) -> None:
    refused = await services.gateways.add(write(mock_url, api_key="invalid"), owner)
    assert refused.status == "error"
    assert "did not accept the key" in refused.status_detail
    away = await services.gateways.add(write("http://127.0.0.1:9/v1", name="Away"), owner)
    assert "cannot reach Away" in away.status_detail


async def test_what_cannot_work_is_refused(
    services: Services, owner: Person, mock_url: str
) -> None:
    gateways = services.gateways
    with pytest.raises(Invalid, match="needs an API key"):
        await gateways.add(write(mock_url, preset="openrouter", api_key=None), owner)
    with pytest.raises(Invalid, match="says that it is Dobby"):
        await gateways.add(write(mock_url, headers={"user-agent": "Other/1.0"}), owner)
    with pytest.raises(Invalid, match="key field"):
        await gateways.add(write(mock_url, headers={"X-Api-Key": "abc"}), owner)
    with pytest.raises(Invalid, match="cannot be sent"):
        await gateways.add(write(mock_url, headers={"X-Team": "a\r\nb"}), owner)
    await gateways.add(write(mock_url), owner)
    with pytest.raises(Conflict):
        await gateways.add(write(mock_url), owner)
    with pytest.raises(NotFound):
        await gateways.refresh("gtw_none")


async def test_what_a_person_enters_survives_a_refresh(
    services: Services, owner: Person, gateway_id: str
) -> None:
    ref = f"{gateway_id}/mock/plain"
    before = await services.models.get(ref)
    assert before.price_provenance == Provenance.GATEWAY
    edit = ModelEdit(
        input_usd_per_million=Decimal(7), output_usd_per_million=Decimal(9), context_tokens=5_000
    )
    await services.models.edit(ref, edit, owner)
    await services.models.learn(ref, {Field.TOOLS: False}, "an error")
    await services.gateways.refresh(gateway_id)
    after = await services.models.get(ref)
    assert (after.input_usd_per_million, after.price_provenance) == (7, Provenance.PERSON)
    assert after.context_tokens == 5_000
    assert after.tools.provenance == Provenance.LEARNED

    undone = ModelEdit(input_usd_per_million=None, output_usd_per_million=None, context_tokens=None)
    back = await services.models.edit(ref, undone, owner)
    assert back.input_usd_per_million == before.input_usd_per_million
    assert back.context_tokens == before.context_tokens


async def test_models_are_found_by_words_in_any_order(services: Services, gateway_id: str) -> None:
    found = await services.models.find("plain mock")
    assert [model.model_id for model in found] == ["mock/plain"]
    assert await services.models.find("%") == []
    assert await services.models.find("", "gtw_other") == []


async def test_a_model_that_is_not_listed_can_be_added(
    services: Services, owner: Person, gateway_id: str
) -> None:
    ref = f"{gateway_id}/hidden/model"
    await services.models.edit(ref, ModelEdit(context_tokens=9_000), owner)
    await services.gateways.refresh(gateway_id)
    assert [model.ref for model in await services.models.find("hidden")] == [ref]
    with pytest.raises(NotFound):
        await services.models.edit("gtw_none/x", ModelEdit(), owner)


async def test_stale_lists_are_asked_for_again(
    services: Services, gateway_id: str, clock: FakeClock
) -> None:
    first = (await services.gateways.get(gateway_id)).refreshed_at
    await services.gateways.refresh_stale()
    assert (await services.gateways.get(gateway_id)).refreshed_at == first
    clock.advance(25 * 3_600)
    await services.gateways.refresh_stale()
    assert (await services.gateways.get(gateway_id)).refreshed_at != first


async def test_removing_a_gateway_takes_its_models_along(
    services: Services, owner: Person, gateway_id: str
) -> None:
    await services.gateways.remove(gateway_id, owner)
    assert await services.gateways.all() == []
    assert await services.models.find() == []


def from_environment(services: Services, settings: Settings) -> EnvironmentGateways:
    parts = (services.gateways, services.models, services.preferences)
    return EnvironmentGateways(settings, services.database, *parts)


async def test_the_environment_sets_up_a_first_gateway_once(
    services: Services, settings: Settings, owner: Person
) -> None:
    named = settings.model_copy(
        update={"openrouter_api_key": SecretStr(KEY), "model": "maker/model"}
    )
    environment = from_environment(services, named)
    await environment.ensure()
    await environment.ensure()
    [gateway] = await services.gateways.all()
    assert (gateway.preset, gateway.key_hint, gateway.status) == ("openrouter", "1234", "untested")
    preferences = await services.preferences.get()
    assert preferences.default_model == f"{gateway.id}/maker/model"

    # A new key in the environment is taken over while nobody has changed the gateway.
    replaced = named.model_copy(update={"openrouter_api_key": SecretStr("sk-another-key-9999")})
    await from_environment(services, replaced).ensure()
    assert (await services.gateways.get(gateway.id)).key_hint == "9999"


async def test_the_environment_never_overrules_a_person(
    services: Services, settings: Settings, owner: Person, mock_url: str
) -> None:
    named = settings.model_copy(
        update={"gateway_url": mock_url, "gateway_key": SecretStr(KEY), "model": "mock/plain"}
    )
    environment = from_environment(services, named)
    await environment.ensure()
    [gateway] = await services.gateways.all()
    mine = write(mock_url, name="Mine", api_key="sk-chosen-by-hand-5678")
    await services.gateways.change(gateway.id, mine, owner)
    await environment.ensure()
    [kept] = await services.gateways.all()
    assert (kept.name, kept.key_hint) == ("Mine", "5678")

    await services.gateways.remove(gateway.id, owner)
    await environment.ensure()
    assert await services.gateways.all() == []


@pytest.mark.parametrize(
    "wrong", [{"gateway_url": "ftp://nowhere"}, {"gateway_preset": "opnrouter", "gateway_url": "x"}]
)
async def test_a_mistake_in_the_environment_does_not_stop_the_rest(
    services: Services, settings: Settings, caplog: pytest.LogCaptureFixture, wrong: dict[str, str]
) -> None:
    key = SecretStr(f"{KEY}\n")
    named = settings.model_copy(update={"openrouter_api_key": key, **wrong})
    await from_environment(services, named).ensure()
    [gateway] = await services.gateways.all()
    assert (gateway.preset, gateway.key_hint) == ("openrouter", "1234")
    assert "not set up" in caplog.text


async def test_the_environment_keeps_an_address_that_was_completed(
    services: Services, settings: Settings
) -> None:
    named = settings.model_copy(update={"gateway_url": "https://g.example/llm"})
    await from_environment(services, named).ensure()
    async with services.database.session() as session:
        row = (await session.scalars(select(GatewayRow))).one()
        row.base_url, row.status = "https://g.example/llm/v1", "ok"
    await from_environment(services, named).ensure()
    [gateway] = await services.gateways.all()
    assert (gateway.base_url, gateway.status) == ("https://g.example/llm/v1", "ok")


async def test_the_demonstration_is_offered_only_while_it_runs(
    services: Services, mock_url: str
) -> None:
    async def offered(address: str | None) -> dict[str, str]:
        parts = (services.database, services.events, services.clock, services.secrets)
        gateways = Gateways(*parts, services.transport, services.models, address)
        return {preset.key: preset.base_url for preset in await gateways.presets()}

    assert "demo" not in await offered(None)
    assert "demo" not in await offered("http://127.0.0.1:9/v1")
    assert (await offered(mock_url))["demo"] == mock_url


async def test_a_model_may_be_edited_while_its_list_arrives(
    services: Services, owner: Person, mock_url: str
) -> None:
    gateway = await services.gateways.add(write(mock_url), owner)
    refs = [f"{gateway.id}/new/{number}" for number in range(8)]
    listed = [ListedModel(ref.partition("/")[2], ref, {}, {}) for ref in refs]

    arriving = asyncio.Event()

    async def list_arrives() -> None:
        async with services.database.session() as session:
            await session.get_one(GatewayRow, gateway.id, with_for_update=True)
            await services.models.replace_list(session, gateway.id, listed, {})
            arriving.set()
            await asyncio.sleep(0.3)

    async def edit(ref: str) -> None:
        await arriving.wait()
        await services.models.edit(ref, ModelEdit(context_tokens=9_000), owner)

    await asyncio.gather(list_arrives(), *(edit(ref) for ref in refs))
    assert {(await services.models.get(ref)).context_tokens for ref in refs} == {9_000}


async def test_requests_carry_the_privacy_terms(
    services: Services, owner: Person, make_call: MakeCall, gateway_id: str
) -> None:
    async def provider(limits: Limits) -> dict[str, object]:
        connection = await services.gateways.connection(gateway_id)
        call = make_call("mock/plain", system="Be brief.")
        model = await services.models.known(call.model_ref)
        plan = make_plan(call, model.facts, connection.preset)
        _, body = write_request(call, plan, connection, limits)
        return body["provider"]

    assert (await provider(Limits()))["data_collection"] == "deny"
    async with services.database.session() as session:
        row = (await session.scalars(select(GatewayRow))).one()
        row.no_training, row.zero_retention = False, True
    assert await provider(Limits(require_no_training=False)) == {
        "data_collection": "allow",
        "zdr": True,
    }
    assert (await provider(Limits(require_no_training=True)))["data_collection"] == "deny"


async def test_the_organisation_can_require_that_nobody_trains(
    services: Services, owner: Person, mock_url: str
) -> None:

    careless = write(mock_url, preset="custom", no_training=False)
    gateway = await services.gateways.add(careless, owner)
    settings = await services.preferences.get()
    policy = settings.organisation.model_copy(update={"require_no_training": True})
    await services.preferences.put(settings.model_copy(update={"organisation": policy}), by="Owner")
    call = ModelCall(
        f"{gateway.id}/mock/plain", [{"role": "user", "content": "x"}], SpendPurpose.TRIAGE
    )
    with pytest.raises(ModelNotAllowed, match="training"):
        await services.model_client.complete(call)


async def test_two_processes_may_set_up_and_refresh_at_the_same_time(
    services: Services, settings: Settings, mock_url: str
) -> None:
    named = settings.model_copy(update={"gateway_url": mock_url, "model": "mock/plain"})
    await asyncio.gather(*(from_environment(services, named).ensure() for _ in range(4)))
    [gateway] = await services.gateways.all()
    refreshed = await asyncio.gather(*(services.gateways.refresh(gateway.id) for _ in range(4)))
    assert {one.status for one in refreshed} == {"ok"}
