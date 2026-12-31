"""A gateway whose exact bytes a test decides, for answers that no well-meaning server gives."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2

from dobby.contract import GatewayWrite, ModelEdit, SpendEntry, SpendPurpose
from dobby.gateway.admission import Admission
from dobby.gateway.client import ModelClient
from dobby.gateway.gateways import Gateways
from dobby.gateway.hiding import Hiding
from dobby.gateway.journal import Journal
from dobby.gateway.payments import Payments
from dobby.gateway.transport import Transport
from dobby.gateway.types import ModelCall, ModelTurn, ToolSpec
from dobby.services import Services

type Respond = Callable[[dict[str, Any]], httpx2.Response]


@dataclass
class ScriptedGateway:
    client: ModelClient
    transport: Transport
    gateways: Gateways
    model_ref: str
    job_id: str
    answers: list[httpx2.Response | Respond | Exception] = field(default_factory=list)
    """Given one after the other. The last one is repeated."""
    requests: list[dict[str, Any]] = field(default_factory=list)

    def call(self, text: str = "Hello", **changes: Any) -> ModelCall:
        values: dict[str, Any] = {
            "model_ref": self.model_ref,
            "messages": [{"role": "user", "content": text}],
            "purpose": SpendPurpose.WORK,
            "prompts": (),
            "job_id": self.job_id,
        }
        return ModelCall(**values | changes)


async def scripted_gateway(
    services: Services,
    job_id: str,
    *,
    preset: str = "custom",
    key: str = "",
    priced: bool = True,
    url: str = "https://gateway.example/v1",
    carrier: httpx2.AsyncBaseTransport | None = None,
) -> ScriptedGateway:
    """With a `carrier` and its `url`, another gateway is asked and nothing is scripted."""

    def respond(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        gateway.requests.append(body)
        answer = gateway.answers.pop(0) if len(gateway.answers) > 1 else gateway.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, httpx2.Response) else answer(body)

    transport = Transport(carrier or httpx2.MockTransport(respond))
    parts = (services.database, services.events, services.clock, services.credentials, transport)
    gateways = Gateways(*parts, services.models)
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Scripted", preset=preset, base_url=url, api_key=key or None)
    async with services.database.session() as session:
        gateway_id = await gateways.insert(session, write, owner.name)
        ref = await services.models.ensure(session, gateway_id, "maker/model")
    if priced:
        edit = ModelEdit.model_validate(
            {"input_usd_per_million": "1", "output_usd_per_million": "2"}
        )
        await services.models.edit(ref, edit, owner)
    client = ModelClient(
        transport,
        gateways,
        services.models,
        Admission(services.preferences, services.policy),
        Payments(services.budget, services.clock),
        Journal(services.database, services.events),
        Hiding(services.database, services.blobs),
        services.prompts,
        services.clock,
    )
    return (gateway := ScriptedGateway(client, transport, gateways, ref, job_id))


def stream(*chunks: object, done: bool = True, **headers: str) -> httpx2.Response:
    """An event stream. Text is sent as it is, anything else as JSON."""
    lines = [chunk if isinstance(chunk, str) else json.dumps(chunk) for chunk in chunks]
    text = "".join(f"data: {line}\n\n" for line in [*lines, *(["[DONE]"] if done else [])])
    return httpx2.Response(
        200, headers={"content-type": "text/event-stream", **headers}, content=text.encode()
    )


def delta(finish: str | None = None, **said: Any) -> dict[str, Any]:
    return {"id": "gen-1", "choices": [{"index": 0, "delta": said, "finish_reason": finish}]}


def usage(incoming: int = 10, outgoing: int = 5, **more: Any) -> dict[str, Any]:
    counts = {"prompt_tokens": incoming, "completion_tokens": outgoing, **more}
    return {"id": "gen-1", "choices": [], "usage": counts}


def refusal(status: int, message: str, **more: Any) -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"message": message, **more}})


OBJECT = {"type": "object", "properties": {"city": {"type": "string"}}}
WEATHER, TIME = ToolSpec("get_weather", "", OBJECT), ToolSpec("get_time", "", OBJECT)
FINE = (delta(content="Fine."), delta("stop"), usage())


async def ask(gateway: ScriptedGateway, *answers: Any, **changes: Any) -> ModelTurn:
    gateway.answers = list(answers)
    return await gateway.client.complete(gateway.call(**changes))


async def ledger(services: Services, gateway: ScriptedGateway) -> list[SpendEntry]:
    return await services.budget.entries(gateway.job_id)


def piece(name: str = "", arguments: str = "", **more: Any) -> dict[str, Any]:
    """A part of a tool call as it is streamed."""
    function = {"name": name} if name else {}
    return delta(tool_calls=[{"function": {**function, "arguments": arguments}, **more}])
