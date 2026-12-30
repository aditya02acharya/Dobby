import pytest

from dobby.core.errors import Invalid
from dobby.gateway.cloud_addresses import settle
from dobby.gateway.presets import PRESETS

AZURE = "https://res.openai.azure.com/openai/v1"
FOUNDRY = "https://res.services.ai.azure.com/openai/v1"
MANTLE = "https://bedrock-mantle.us-east-1.api.aws/v1"
VERTEX = "https://aiplatform.googleapis.com/v1/projects/p-1/locations/global/endpoints/openapi"


@pytest.mark.parametrize(
    ("pasted", "preset", "expected", "model"),
    [
        (
            "https://res.openai.azure.com/openai/deployments/my%20gpt/chat/completions"
            "?api-version=2024-10-21",
            "azure",
            AZURE,
            "my gpt",
        ),
        ("https://res.openai.azure.com/", "azure", AZURE, ""),
        ("res.openai.azure.com/openai/v1/responses", "azure", AZURE, ""),
        ("https://res.services.ai.azure.com/api/projects/one", "azure", FOUNDRY, ""),
        ("https://res.services.ai.azure.com/anthropic/v1/messages", "azure", FOUNDRY, ""),
        (
            "https://res.services.ai.azure.com/models/chat/completions?api-version=2024-05-01",
            "azure",
            FOUNDRY,
            "",
        ),
        (f"{MANTLE}/chat/completions", "bedrock", MANTLE, ""),
        ("https://bedrock-mantle.us-east-1.api.aws/anthropic/v1/messages", "bedrock", MANTLE, ""),
        (
            "https://bedrock-runtime.eu-west-1.amazonaws.com",
            "bedrock-runtime",
            "https://bedrock-runtime.eu-west-1.amazonaws.com/openai/v1",
            "",
        ),
        (
            "https://bedrock-runtime-fips.us-west-2.api.aws/openai/v1",
            "bedrock-runtime",
            "https://bedrock-runtime-fips.us-west-2.api.aws/openai/v1",
            "",
        ),
        (f"{VERTEX}/chat/completions", "vertex", VERTEX, ""),
        ("https://api.anthropic.com/v1/messages", "anthropic", "https://api.anthropic.com/v1", ""),
        ("https://apim.example/openai/deployments/d?api-version=1", "custom", None, ""),
    ],
)
def test_addresses_as_people_copy_them(
    pasted: str, preset: str, expected: str | None, model: str
) -> None:
    settled = settle("custom", pasted, {})
    assert (settled.preset.key, settled.model_id) == (preset, model)
    assert settled.base_url == (expected or pasted)


@pytest.mark.parametrize(
    ("preset", "place", "expected"),
    [
        ("bedrock", {"region": "us-east-1"}, MANTLE),
        ("vertex", {"project": "p-1"}, VERTEX),
        (
            "vertex",
            {"project": "p-1", "location": "europe-west4"},
            "https://europe-west4-aiplatform.googleapis.com/v1/projects/p-1/locations/europe-west4"
            "/endpoints/openapi",
        ),
        (
            "vertex",
            {"project": "p-1", "location": "eu"},
            "https://aiplatform.eu.rep.googleapis.com/v1/projects/p-1/locations/eu"
            "/endpoints/openapi",
        ),
        ("anthropic", {}, "https://api.anthropic.com/v1"),
        ("deepseek", {}, "https://api.deepseek.com"),
    ],
)
def test_addresses_that_are_filled_in(preset: str, place: dict[str, str], expected: str) -> None:
    assert settle(preset, "", place).base_url == expected


@pytest.mark.parametrize(
    ("preset", "pasted", "place", "said"),
    [
        ("bedrock", "", {}, "AWS region"),
        ("bedrock", "", {"region": "x.evil/"}, "AWS region"),
        ("vertex", "", {}, "Project id"),
        ("vertex", "https://aiplatform.googleapis.com", {}, "which project"),
        ("azure", "", {}, "such as https://RESOURCE.openai.azure.com"),
        ("custom", "", {}, "Enter the address"),
        ("azure", "https://eastus.api.cognitive.microsoft.com/", {}, "belongs to a region"),
        ("azure", "https://ai.azure.com/build/overview?tid=1", {}, "web page of Azure"),
    ],
)
def test_what_is_missing_is_said(
    preset: str, pasted: str, place: dict[str, str], said: str
) -> None:
    with pytest.raises(Invalid, match=said):
        settle(preset, pasted, place)


def test_an_azure_address_is_azure_whatever_was_chosen() -> None:
    settled = settle("openai", "https://res.openai.azure.com/openai/v1", {})
    assert settled.preset.key == "azure"


@pytest.mark.parametrize("area", ["", "us.", "global."])
def test_claude_on_bedrock_speaks_messages_wherever_it_runs(area: str) -> None:
    assert PRESETS["bedrock"].wire_of(f"{area}anthropic.claude-opus-5-5") == "messages"


def test_every_preset_says_what_it_takes() -> None:
    for preset in PRESETS.values():
        public = preset.public()
        assert public.sign_ins, preset.key
        assert public.note, preset.key
        named = {field.name for field in public.fields}
        assert all(f"{{{name}}}" in public.base_url for name in named), preset.key
