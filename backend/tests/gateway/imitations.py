"""Help for tests against the imitations of providers, and a conversation like that of a job."""

from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, override
from urllib.parse import urlsplit

import httpx2
from fastapi import FastAPI
from mock_gateway.providers.tokens import CLIENT, SECRET, TENANT, TokenServer
from mock_gateway.testing import running

from dobby.contract import Gateway, GatewaySignInWrite, GatewayWrite, ModelEdit, SignInMethod
from dobby.gateway.types import ModelCall, ModelTurn, ToolSpec
from dobby.services import Services

from .conftest import MakeCall

CITY = {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}
WEATHER = ToolSpec("get_weather", "The weather in a city.", CITY)
TIME = ToolSpec("get_time", "The time in a city.", CITY)
ENTRA: dict[str, Any] = {
    "method": SignInMethod.ENTRA,
    "tenant_id": TENANT,
    "client_id": CLIENT,
    "client_secret": SECRET,
    "scope": "api://company-gateway",
}


@contextmanager
def serving(app: FastAPI) -> Generator[str]:
    with running(app) as url:
        yield url


class Redirecting(httpx2.AsyncHTTPTransport):
    """Sends requests for the fixed addresses of login servers to an imitation instead."""

    def __init__(self, target: str) -> None:
        super().__init__()
        self._target = urlsplit(target)
        self.hosts: list[str] = []

    @override
    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.hosts.append(request.url.host)
        host, port = self._target.hostname, self._target.port
        request.url = request.url.copy_with(scheme="http", host=host, port=port)
        return await super().handle_async_request(request)


@asynccontextmanager
async def logins_at(services: Services, server: TokenServer) -> AsyncGenerator[Redirecting]:
    with serving(server.app()) as url:
        transport, before = Redirecting(url), services.tokens.http
        services.tokens.http = httpx2.AsyncClient(transport=transport)
        yield transport
        await services.tokens.http.aclose()
        services.tokens.http = before


async def add(services: Services, name: str, url: str, preset: str, **more: Any) -> Gateway:
    owner = (await services.people.everyone())[0]
    if isinstance(sign_in := more.get("sign_in"), dict):
        more["sign_in"] = GatewaySignInWrite(**sign_in)
    write = GatewayWrite(name=name, preset=preset, base_url=url, **more)
    return await services.gateways.add(write, owner)


async def priced(services: Services, gateway: Gateway, model_id: str) -> str:
    """A model whose price somebody entered, so that a job may use it."""
    ref = f"{gateway.id}/{model_id}"
    owner = (await services.people.everyone())[0]
    price = {"input_usd_per_million": "4", "output_usd_per_million": "20"}
    price["cached_usd_per_million"] = "1"
    await services.models.edit(ref, ModelEdit.model_validate(price), owner)
    return ref


def job_call(
    make_call: MakeCall, ref: str, said: list[dict[str, Any]], step: int, **more: Any
) -> ModelCall:
    """What a job sends at a step: what was said, and then one more line."""
    state = f"Step {step}: use get_weather and get_time." if step < 2 else f"Step {step}: answer."
    request = {"role": "user", "content": "Compare the cities. " * 40}
    messages = [request, *said, {"role": "user", "content": state}]
    values: dict[str, Any] = {"system": "You are thorough. " * 80, "tools": [WEATHER, TIME]}
    return make_call("", model_ref=ref, messages=messages, **values | more)


async def work(
    services: Services, make_call: MakeCall, ref: str, steps: int = 4, **more: Any
) -> list[ModelTurn]:
    """Several steps of a job with tools, each with everything that was said before."""
    said: list[dict[str, Any]] = []
    turns = []
    for step in range(steps):
        call = job_call(make_call, ref, said, step, **more)
        turn = await services.model_client.complete(call)
        turns.append(turn)
        said += [call.messages[-1], turn.raw]
        for call in turn.tool_calls:
            assert call.error is None, call
            result = f"Result of {call.name} at step {step}. " * 20
            said.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return turns
