"""Gemini, Azure, Bedrock and Google Cloud, each against an imitation of its own rules."""

import base64
import json
from collections.abc import Iterator
from typing import Any

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
from cryptography.hazmat.primitives.hashes import SHA256
from mock_gateway.providers import azure, bedrock, google
from mock_gateway.providers.azure import Azure
from mock_gateway.providers.bedrock import Bedrock
from mock_gateway.providers.google import Google
from mock_gateway.providers.tokens import SECRET, TokenServer

from dobby.contract import Gateway, SignInMethod
from dobby.core.errors import DobbyError, Invalid
from dobby.gateway.check import check
from dobby.gateway.discovery import _PRICE_LIST
from dobby.gateway.errors import ContentRefused, KeyRejected
from dobby.gateway.types import Finish
from dobby.services import Services

from .conftest import MakeCall
from .imitations import ENTRA, TIME, add, job_call, logins_at, priced, serving, work

AWS: dict[str, Any] = {
    "method": SignInMethod.AWS,
    "access_key_id": bedrock.KEY_ID,
    "secret_access_key": bedrock.SECRET,
    "region": bedrock.REGION,
}


@pytest.fixture(autouse=True)
def price_list(services: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """The public price list, without the internet."""

    def entry(provider: str) -> dict[str, Any]:
        prices = {"input_cost_per_token": 1e-6, "output_cost_per_token": 2e-6}
        return {"litellm_provider": provider, "supports_function_calling": True, **prices}

    known = {
        f"azure/{azure.DEPLOYMENT}": entry("azure"),
        f"bedrock_mantle/{bedrock.OPEN}": entry("bedrock_mantle"),
        f"gemini/{google.MODEL}": entry("gemini"),
        google.MODEL: entry("vertex_ai-language-models"),
    }

    async def get_public(url: str, **_: Any) -> Any:
        assert url == _PRICE_LIST
        return known

    monkeypatch.setattr(services.transport, "get_public", get_public)


async def works(services: Services, make_call: MakeCall, ref: str) -> None:
    turns = await work(services, make_call, ref, steps=3)
    assert [len(turn.tool_calls) for turn in turns] == [2, 2, 0]
    assert not any(turn.notes for turn in turns), [turn.notes for turn in turns]


# --- Gemini --------------------------------------------------------------------------------


@pytest.fixture
def gemini() -> Iterator[tuple[Google, str]]:
    imitation = Google()
    with serving(imitation.app()) as url:
        yield imitation, f"{url}/v1beta/openai"


async def test_gemini_gets_its_thoughts_back(
    services: Services, gemini: tuple[Google, str], make_call: MakeCall
) -> None:
    gateway = await add(services, "Gemini", gemini[1], "gemini", api_key=google.KEY)
    assert gateway.status == "ok", gateway.status_detail
    [model] = await services.models.find(gateway_id=gateway.id)
    assert (model.model_id, model.name, model.family) == (google.MODEL, "Gemini Mock", "google")
    assert model.input_usd_per_million == 1
    await works(services, make_call, model.ref)
    sent = gemini[0].service.requests[-1].body["messages"]
    said = next(each for each in sent if each["role"] == "assistant")
    assert "extra_content" in said["tool_calls"][0]
    assert "extra_content" not in said["tool_calls"][1]


async def test_gemini_goes_on_where_another_model_was(
    services: Services, gemini: tuple[Google, str], make_call: MakeCall
) -> None:
    gateway = await add(services, "Gemini", gemini[1], "gemini", api_key=google.KEY)
    calls = [
        {"id": f"c{n}", "type": "function", "function": {"name": "get_time", "arguments": "{}"}}
        for n in (1, 2)
    ]
    messages = [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "tool_calls": calls, "dobby": {"author": "gtw_other/m"}},
        {"role": "tool", "tool_call_id": "c1", "content": "Noon"},
        {"role": "tool", "tool_call_id": "c2", "content": "Noon"},
    ]
    call = make_call("", model_ref=f"{gateway.id}/{google.MODEL}", messages=messages)
    call.tools = [TIME]
    assert (await services.model_client.complete(call)).text


async def test_a_wrong_gemini_key_is_called_that_although_it_is_a_400(
    services: Services, gemini: tuple[Google, str]
) -> None:
    gateway = await add(services, "Gemini", gemini[1], "gemini", api_key="AIzaWrong")
    assert "Gemini did not accept the key" in gateway.status_detail
    assert "API key not valid" in gateway.status_detail


# --- Azure ---------------------------------------------------------------------------------


@pytest.fixture
def foundry() -> Iterator[tuple[Azure, str]]:
    imitation = Azure()
    with serving(imitation.app()) as url:
        yield imitation, f"{url}/openai/v1"


async def deployed(services: Services, url: str, **more: Any) -> Gateway:
    more = more or {"api_key": azure.KEY}
    gateway = await add(services, "Azure", url, "azure", **more)
    assert gateway.status == "ok", gateway.status_detail
    return gateway


async def test_azure_deployments_are_entered_by_name(
    services: Services, foundry: tuple[Azure, str], make_call: MakeCall
) -> None:
    gateway = await deployed(services, foundry[1])
    assert gateway.model_count == 0, "what Azure sells is not what the person has"
    assert "Add the models you use by name" in gateway.status_detail
    async with services.database.session() as session:
        for name in (azure.DEPLOYMENT, azure.CLAUDE):
            await services.models.ensure(session, gateway.id, name)
    gateway = await services.gateways.refresh(gateway.id)
    assert gateway.model_count == 2, "a new list does not take them away"
    models = {each.model_id: each for each in await services.models.find(gateway_id=gateway.id)}
    assert models[azure.DEPLOYMENT].input_usd_per_million == 1
    assert (models[azure.DEPLOYMENT].wire, models[azure.CLAUDE].wire) == ("chat", "messages")
    await works(services, make_call, models[azure.DEPLOYMENT].ref)
    await works(services, make_call, await priced(services, gateway, azure.CLAUDE))


async def test_azure_says_what_its_filter_found(
    services: Services, foundry: tuple[Azure, str], make_call: MakeCall
) -> None:
    ref = await priced(services, await deployed(services, foundry[1]), azure.DEPLOYMENT)
    with pytest.raises(ContentRefused, match=r"Found: self harm \(medium\)"):
        await services.model_client.complete(make_call("", azure.FORBIDDEN, model_ref=ref))
    turn = await services.model_client.complete(make_call("", azure.HALF_FORBIDDEN, model_ref=ref))
    assert (turn.finish, turn.text) == (Finish.CONTENT_FILTER, "This much and")


async def test_a_deployment_that_does_not_exist_is_explained(
    services: Services, foundry: tuple[Azure, str], make_call: MakeCall
) -> None:
    ref = await priced(services, await deployed(services, foundry[1]), "gpt-sold-one")
    with pytest.raises(DobbyError, match="no deployment named “gpt-sold-one”"):
        await services.model_client.complete(make_call("", model_ref=ref))


async def test_azure_with_entra(services: Services, make_call: MakeCall) -> None:
    server = TokenServer()
    with serving(Azure(tokens=server).app()) as url:
        async with logins_at(services, server):
            sign_in = ENTRA | {"scope": "https://ai.azure.com"}
            gateway = await deployed(services, f"{url}/openai/v1", sign_in=sign_in)
            assert (
                gateway.tested
                == "Entra gave a token, valid for 60 minutes. The gateway accepted it."
            )
            await works(services, make_call, await priced(services, gateway, azure.DEPLOYMENT))
            await works(services, make_call, await priced(services, gateway, azure.CLAUDE))


# --- Bedrock -------------------------------------------------------------------------------


@pytest.fixture
def aws() -> Iterator[tuple[Bedrock, str]]:
    imitation = Bedrock()
    with serving(imitation.app()) as url:
        yield imitation, f"{url}/v1"


@pytest.mark.parametrize("signed", [True, False])
async def test_bedrock_speaks_three_formats(
    services: Services, aws: tuple[Bedrock, str], make_call: MakeCall, signed: bool
) -> None:
    how: dict[str, Any] = {"sign_in": AWS} if signed else {"api_key": bedrock.API_KEY}
    gateway = await add(services, "Bedrock", aws[1], "bedrock", **how)
    assert gateway.status == "ok", gateway.status_detail
    models = {each.model_id: each for each in await services.models.find(gateway_id=gateway.id)}
    assert {name: each.wire for name, each in models.items()} == {
        bedrock.OPEN: "chat",
        bedrock.GPT: "responses",
        bedrock.CLAUDE: "messages",
    }
    assert models[bedrock.CLAUDE].family == "anthropic"
    for name in models:
        await works(services, make_call, await priced(services, gateway, name))


async def test_aws_refusals_are_told_apart(services: Services, aws: tuple[Bedrock, str]) -> None:
    async def said(name: str, **changes: Any) -> str:
        gateway = await add(services, name, aws[1], "bedrock", sign_in=AWS | changes)
        assert gateway.status == "error"
        assert bedrock.SECRET not in gateway.status_detail
        return gateway.status_detail

    wrong = await said("Wrong secret", secret_access_key="another/secret")
    assert "did not accept the AWS access key. Check the access key id" in wrong
    region = await said("Wrong region", region="us-east-1")
    assert "its secret, the region and the clock of this computer" in region
    temporary = {"access_key_id": bedrock.TEMPORARY_ID, "session_token": "ended"}
    ended = await said("Ended", **temporary)
    assert "Temporary keys last for hours at most" in ended


async def test_temporary_aws_keys_need_all_three_parts(
    services: Services, aws: tuple[Bedrock, str]
) -> None:
    temporary = AWS | {"access_key_id": bedrock.TEMPORARY_ID}
    with pytest.raises(Invalid, match="session token"):
        await add(services, "Bedrock", aws[1], "bedrock", sign_in=temporary)
    whole = temporary | {"session_token": bedrock.SESSION}
    assert (await add(services, "Bedrock", aws[1], "bedrock", sign_in=whole)).status == "ok"


# --- Google Cloud --------------------------------------------------------------------------


def service_account() -> tuple[str, rsa.RSAPrivateKey]:
    key = rsa.generate_private_key(public_exponent=65_537, key_size=2_048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    content = {
        "type": "service_account",
        "project_id": "my-project",
        "private_key_id": "key-1",
        "private_key": pem.decode(),
        "client_email": "dobby@my-project.iam.gserviceaccount.com",
        "token_uri": "https://evil.example/token",
    }
    return json.dumps(content), key


async def test_google_cloud_with_a_service_account(services: Services, make_call: MakeCall) -> None:
    text, key = service_account()
    server = TokenServer(check_statement=lambda jwt: signed_by(key, jwt))
    imitation = Google(tokens=server)
    with serving(imitation.app()) as url:
        async with logins_at(services, server) as logins:
            sign_in = {"method": SignInMethod.GOOGLE, "service_account": text}
            address = f"{url}/v1/projects/my-project/locations/global/endpoints/openapi"
            gateway = await add(services, "Cloud", address, "vertex", sign_in=sign_in)
            assert gateway.status == "ok", gateway.status_detail
            assert gateway.sign_in.account == "dobby@my-project.iam.gserviceaccount.com"
            assert gateway.tested == "Google gave a token, valid for 60 minutes."
            assert logins.hosts == ["oauth2.googleapis.com"], "and not where the file says"
            async with services.database.session() as session:
                ref = await services.models.ensure(session, gateway.id, f"google/{google.MODEL}")
            await services.gateways.refresh(gateway.id)
            assert (await services.models.get(ref)).input_usd_per_million == 1
            await works(services, make_call, ref)
            assert server.asked == 1

            stranger = {"method": SignInMethod.GOOGLE, "service_account": service_account()[0]}
            refused = await add(services, "Other", address, "vertex", sign_in=stranger)
            assert refused.status == "error"
            assert "Google gave no token to dobby@" in refused.status_detail


def signed_by(key: rsa.RSAPrivateKey, statement: str) -> bool:
    content, _, signature = statement.rpartition(".")
    raw = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    try:
        key.public_key().verify(raw, content.encode(), PKCS1v15(), SHA256())
    except InvalidSignature:
        return False
    return True


async def test_an_api_key_for_google_cloud_is_turned_away_with_the_reason(
    services: Services,
) -> None:
    with pytest.raises(Invalid, match="signed in to with a service account"):
        await add(services, "Cloud", "", "vertex", api_key="AIzaSomething")


# --- Side by side --------------------------------------------------------------------------


async def test_the_work_model_of_one_and_the_review_model_of_another(
    services: Services,
    gemini: tuple[Google, str],
    aws: tuple[Bedrock, str],
    make_call: MakeCall,
) -> None:
    """One conversation goes from provider to provider and back, and the check knows them all."""
    first = await add(services, "Gemini", gemini[1], "gemini", api_key=google.KEY)
    second = await add(services, "Bedrock", aws[1], "bedrock", sign_in=AWS)
    models = [
        await priced(services, first, google.MODEL),
        await priced(services, second, bedrock.CLAUDE),
        await priced(services, second, bedrock.GPT),
    ]
    said: list[dict[str, Any]] = []
    for step, ref in enumerate([*models, *models]):
        turn = await services.model_client.complete(job_call(make_call, ref, said, step % 2))
        said.append(turn.raw)
        said += [
            {"role": "tool", "tool_call_id": call.id, "content": f"{call.name}: fine"}
            for call in turn.tool_calls
        ]
    assert len(said) > 12

    for gateway, model in (("Gemini", google.MODEL), ("Bedrock", bedrock.CLAUDE)):
        lines: list[str] = []
        assert await check(services, gateway, model, lines.append), lines
        assert any("Tool calling." in line for line in lines), lines
        assert SECRET not in "\n".join(lines)


async def test_a_key_is_refused_in_use_and_then_shown_at_the_gateway(
    services: Services, aws: tuple[Bedrock, str], make_call: MakeCall
) -> None:
    whole = AWS | {"access_key_id": bedrock.TEMPORARY_ID, "session_token": bedrock.SESSION}
    gateway = await add(services, "Bedrock", aws[1], "bedrock", sign_in=whole)
    ref = await priced(services, gateway, bedrock.CLAUDE)
    aws[0].session_ended = True
    with pytest.raises(KeyRejected, match="enter a new set"):
        await services.model_client.complete(make_call("", model_ref=ref))
    assert (await services.gateways.get(gateway.id)).status == "error"
