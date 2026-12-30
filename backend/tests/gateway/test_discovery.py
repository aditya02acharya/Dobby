"""What each kind of gateway publishes, from answers in the form they are documented."""

from decimal import Decimal
from typing import Any

import httpx2
import pytest

from dobby.gateway.cards import read_cards
from dobby.gateway.discovery import Discovery, discover
from dobby.gateway.facts import Field
from dobby.gateway.failures import RequestFailed
from dobby.gateway.presets import preset_named
from dobby.gateway.sign_in.base import KeySignIn
from dobby.gateway.transport import Connection, Transport

type Answers = dict[str, Any]


async def ask(preset: str, base_url: str, answers: Answers) -> tuple[Discovery, list[Any]]:
    """`answers` maps a path, or a part of the address, to JSON, or to a status."""
    asked: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        for part, answer in answers.items():
            if str(request.url).endswith(part):
                if isinstance(answer, int):
                    return httpx2.Response(answer, json={"error": {"message": "no"}})
                if isinstance(answer, str):
                    return httpx2.Response(200, text=answer)
                return httpx2.Response(200, json=answer)
        return httpx2.Response(404, text="nothing")

    http = httpx2.AsyncClient(transport=httpx2.MockTransport(respond))
    transport = Transport(http)
    connection = Connection(
        id="gtw_1",
        name="Test",
        preset=preset_named(preset),
        base_url=base_url,
        sign_in=KeySignIn("secret-key"),
        headers={"X-Team": "one"},
        no_training=True,
        zero_retention=False,
        status="untested",
    )
    try:
        return await discover(transport, connection), asked
    finally:
        await transport.close()


OPENROUTER_CARD = {
    "id": "maker/model",
    "name": "Maker: Model",
    "context_length": 200_000,
    "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
    "pricing": {
        "prompt": "0.000003",
        "completion": "0.000015",
        "input_cache_read": "0.0000003",
        "request": "0",
    },
    "top_provider": {"context_length": 180_000, "max_completion_tokens": 64_000},
    "supported_parameters": ["tools", "tool_choice", "structured_outputs", "response_format"],
}


async def test_openrouter_publishes_nearly_everything() -> None:
    router = OPENROUTER_CARD | {"id": "a/auto", "pricing": {"prompt": "-1", "completion": "-1"}}
    painter = OPENROUTER_CARD | {"id": "a/p", "architecture": {"output_modalities": ["image"]}}
    cards = {"data": [OPENROUTER_CARD, router, painter, "broken", {"name": "no id"}]}
    found, asked = await ask(
        "openrouter", "https://openrouter.ai/api/v1", {"/models": cards, "/key": {"data": {}}}
    )
    model, auto = found.models
    assert model.facts[Field.INPUT_USD] == "0.000003"
    assert model.facts[Field.CONTEXT] == 180_000
    assert model.facts[Field.MAX_OUTPUT] == 64_000
    assert model.facts[Field.TOOLS] is True
    assert model.facts[Field.REASONING] is False
    assert model.facts[Field.VISION] is True
    assert model.family == "maker"
    assert Field.INPUT_USD not in auto.facts  # -1 means that it depends
    assert [request.url.path for request in asked] == ["/api/v1/models", "/api/v1/key"]
    assert asked[0].headers["authorization"] == "Bearer secret-key"
    assert asked[0].headers["user-agent"].startswith("Dobby/")
    assert asked[0].headers["x-team"] == "one"


async def test_a_public_model_list_does_not_hide_a_wrong_key() -> None:
    answers = {"/models": {"data": [OPENROUTER_CARD]}, "/key": 401}
    with pytest.raises(RequestFailed) as error:
        await ask("openrouter", "https://openrouter.ai/api/v1", answers)
    assert error.value.status == 401


async def test_a_missing_page_for_the_key_is_no_wrong_key() -> None:
    found, _ = await ask("openrouter", "https://proxy.example/v1", {"/models": {"data": []}})
    assert found.models == []


async def test_a_bare_list_leaves_everything_unknown() -> None:
    names = ["some-model", "text-embedding-3", "whisper-1"]
    listing = {"object": "list", "data": [{"id": name, "object": "model"} for name in names]}
    found, _ = await ask("custom", "https://g.example/v1", {"/models": listing})
    [model] = found.models
    assert (model.id, model.name, model.facts) == ("some-model", "some-model", {})
    assert found.catalog == {}


async def test_a_missing_version_in_the_address_is_added() -> None:
    answers = {"/llm/v1/models": {"data": [{"id": "m"}]}}
    found, _ = await ask("custom", "https://g.example/llm", answers)
    assert found.base_url == "https://g.example/llm/v1"
    found, _ = await ask("custom", "https://g.example/llm", answers | {"/llm/models": "<html>"})
    assert found.base_url == "https://g.example/llm/v1"


async def test_litellm_tells_prices_for_its_own_names() -> None:
    def deployment(price: float) -> dict[str, Any]:
        info = {
            "input_cost_per_token": price,
            "output_cost_per_token": price * 2,
            "max_input_tokens": 1_000,
            "supports_function_calling": True,
            "supports_vision": None,
        }
        return {"model_name": "fast", "model_info": info}

    answers = {
        "/v1/models": {"data": [{"id": "fast"}]},
        "g.example/model/info": {"data": [deployment(1e-6), deployment(3e-6)]},
    }
    found, _ = await ask("litellm", "http://g.example/v1", answers)
    facts = found.models[0].facts
    assert Decimal(facts[Field.INPUT_USD]) == Decimal("0.000003")  # the dearest deployment
    assert (facts[Field.TOOLS], facts[Field.CONTEXT]) == (True, 1_000)
    assert Field.VISION not in facts

    def named(provider: str) -> dict[str, Any]:
        entry = deployment(0)
        return {"data": [{**entry, "model_info": entry["model_info"] | provider_of(provider)}]}

    def provider_of(name: str) -> dict[str, str]:
        return {"litellm_provider": name}

    for provider, price in (("openai", None), ("ollama_chat", "0")):
        answers["g.example/model/info"] = named(provider)
        found, _ = await ask("litellm", "http://g.example/v1", answers)
        assert found.models[0].facts.get(Field.INPUT_USD) == price  # zero there means unknown

    found, _ = await ask(
        "litellm",
        "http://g.example/v1",
        {"g.example/model/info": 403, "/v1/models": {"data": [{"id": "fast"}]}},
    )
    assert found.models[0].facts == {}  # a virtual key may not ask


async def test_ollama_and_lm_studio_are_free_and_tell_their_real_window() -> None:
    answers = {
        "/v1/models": {"data": [{"id": "llama:8b"}, {"id": "large:120b-cloud"}]},
        "/api/ps": {"models": [{"model": "llama:8b", "context_length": 4096}]},
        "/api/show": {"capabilities": ["completion", "tools"]},
    }
    found, _ = await ask("ollama", "http://localhost:11434/v1", answers)
    facts = found.models[0].facts
    assert (facts[Field.CONTEXT], facts[Field.TOOLS], facts[Field.VISION]) == (4096, True, False)
    assert facts[Field.TOOL_CHOICE] is False, "Ollama ignores it, so no answer is forced by it"
    assert "large:120b-cloud" not in found.catalog  # runs at Ollama, which charges for it
    assert found.catalog["llama:8b"] == {Field.INPUT_USD: "0", Field.OUTPUT_USD: "0"}

    about = {
        "key": "qwen",
        "max_context_length": 32_768,
        "loaded_instances": [{"config": {"context_length": 8_192}}],
        "capabilities": {"vision": False, "trained_for_tool_use": True},
    }
    answers = {"/api/v1/models": {"models": [about]}, "/v1/models": {"data": [{"id": "qwen"}]}}
    found, _ = await ask("lmstudio", "http://localhost:1234/v1", answers)
    assert found.models[0].facts[Field.CONTEXT] == 8_192


async def test_prices_come_from_the_public_list_where_the_gateway_has_none() -> None:
    entry = {
        "litellm_provider": "openai",
        "input_cost_per_token": 2e-06,
        "output_cost_per_token": 8e-06,
        "input_cost_per_token_above_200k_tokens": 4e-06,
        "max_input_tokens": 400_000,
    }
    answers = {
        "api.openai.com/v1/models": {"data": [{"id": "small"}, {"id": "elsewhere"}]},
        "context_window.json": {
            "small": entry,
            "elsewhere": entry | {"litellm_provider": "azure"},
        },
    }
    found, asked = await ask("openai", "https://api.openai.com/v1", answers)
    assert found.catalog["small"][Field.INPUT_USD] == "0.000002"
    assert found.catalog["small"][Field.PRICE_TIERS][0]["min_prompt_tokens"] == 200_000
    assert "elsewhere" not in found.catalog
    assert "authorization" not in asked[-1].headers  # the key goes to its gateway only
    assert "x-team" not in asked[-1].headers

    for unusable in (404, ["a list"]):
        answers["context_window.json"] = unusable
        found, _ = await ask("openai", "https://api.openai.com/v1", answers)
        assert found.catalog == {}
        assert "enter the prices" in found.remark


@pytest.mark.parametrize(
    "price", ["3.00", 3, "free", None, "-1", True]
)  # per million, no number, unknown
def test_a_price_that_cannot_be_one_is_unknown_and_never_zero(price: object) -> None:
    [model] = read_cards([{"id": "m", "pricing": {"prompt": price, "completion": "0.000001"}}])
    assert Field.INPUT_USD not in model.facts
    assert Field.OUTPUT_USD not in model.facts
