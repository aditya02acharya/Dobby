"""The models that an owner chooses for the parts of the work."""

import httpx2
import pytest

from dobby.contract import ModelEdit, Person
from dobby.services import Services
from tests.support.company import OTHER_MODEL, model, owner, people

__all__ = ["model", "owner", "people"]


@pytest.mark.parametrize("role", ["default_model", "review_model", "small_model"])
async def test_a_model_that_is_not_there_is_refused(client: httpx2.AsyncClient, role: str) -> None:
    settings = (await client.get("/settings")).json()
    refused = await client.put("/settings", json=settings | {role: "gw_none/ghost"})
    assert refused.status_code == 422
    message = refused.json()["error"]["message"]
    assert "was not changed. The model gw_none/ghost is not offered" in message
    assert (await client.get("/settings")).json() == settings


async def test_a_model_that_is_switched_off(
    client: httpx2.AsyncClient, services: Services, model: str, owner: Person
) -> None:
    chosen = (await client.get("/settings")).json() | {"small_model": OTHER_MODEL}
    assert (await client.put("/settings", json=chosen)).status_code == 200
    await services.models.edit(model, ModelEdit(enabled=False), owner)
    refused = await client.put("/settings", json=chosen | {"review_model": model})
    assert refused.status_code == 422
    assert "switched off" in refused.json()["error"]["message"]
    # What was chosen before does not hold up another setting.
    changed = chosen | {"timezone": "Europe/Berlin"}
    assert (await client.put("/settings", json=changed)).status_code == 200
