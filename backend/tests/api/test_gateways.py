from collections.abc import Generator

import httpx2
import pytest
from mock_gateway.testing import running_gateway

from tests.support.sign_in import use_session


@pytest.fixture(scope="module")
def mock_url() -> Generator[str]:
    with running_gateway() as url:
        yield url


async def test_from_an_empty_page_to_a_tested_model(
    client: httpx2.AsyncClient, mock_url: str
) -> None:
    presets = (await client.get("/gateways/presets")).json()
    keys = {preset["key"] for preset in presets}
    assert {"openrouter", "agentrouter", "litellm", "ollama", "custom"} <= keys
    assert (await client.get("/gateways")).json() == []

    write = {"name": "Mock", "preset": "demo", "base_url": mock_url, "api_key": "sk-secret-1111"}
    added = await client.post("/gateways", json=write)
    assert added.status_code == 201
    gateway = added.json()
    assert (gateway["status"], gateway["is_demo"]) == ("ok", True)
    assert "sk-secret" not in added.text

    models = (await client.get("/models", params={"q": "plain", "gateway": gateway["id"]})).json()
    ref = models[0]["ref"]
    edited = await client.patch("/models", params={"ref": ref}, json={"context_tokens": 64_000})
    assert edited.json()["context_tokens"] == 64_000
    probed = await client.post("/models/probe", params={"ref": ref})
    tools = probed.json()["tools"]
    assert (tools["value"], tools["provenance"]) == (True, "probe")

    refreshed = await client.post(f"/gateways/{gateway['id']}/refresh")
    assert refreshed.json()["model_count"] > 10
    changed = await client.put(f"/gateways/{gateway['id']}", json=write | {"name": "Other"})
    assert changed.json()["name"] == "Other"
    assert (await client.delete(f"/gateways/{gateway['id']}")).status_code == 204
    assert (await client.get("/models")).json() == []


async def test_mistakes_are_explained(client: httpx2.AsyncClient) -> None:
    wrong = {"name": "X", "base_url": "not an address"}
    answer = await client.post("/gateways", json=wrong)
    assert answer.status_code in (400, 422)
    missing = await client.post("/models/probe", params={"ref": "gtw_x/y"})
    assert missing.status_code == 404


async def test_members_use_models_and_owners_set_them_up(client: httpx2.AsyncClient) -> None:
    [owner] = (await client.get("/people")).json()
    secret = {"passcode": "correct horse"}
    await client.put(f"/people/{owner['id']}", json={"name": "Ann", "role": "owner"} | secret)
    await client.post("/people", json={"name": "Ben", "role": "member"} | secret)
    signed_in = await client.post("/session", json={"name": "Ben"} | secret)
    use_session(client, signed_in.cookies["dobby_session"])
    assert (await client.get("/gateways")).status_code == 200
    write = {"name": "X", "base_url": "https://x.example"}
    assert (await client.post("/gateways", json=write)).status_code == 403
    assert (await client.patch("/models", params={"ref": "a/b"}, json={})).status_code == 403
