"""What the imitations have in common: answering with scripted models, and remembering requests."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from ..app import json_object as read_body
from ..delivery import send
from ..errors import GatewayError
from ..exchange import Exchange, finish_exchange
from ..model import Model
from ..request import ModelRequest
from ..rules import check_request
from ..wires import WireFormat

type ErrorBody = Callable[[GatewayError], Any]


@dataclass
class Seen:
    """A request as it arrived, for tests to look at."""

    path: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class Service:
    title: str
    error_body: ErrorBody
    models: dict[str, Model] = field(default_factory=dict)
    requests: list[Seen] = field(default_factory=list)

    def app(self) -> FastAPI:
        app = FastAPI(title=self.title)

        async def explain(_: Request, error: Exception) -> Response:
            assert isinstance(error, GatewayError)
            return JSONResponse(self.error_body(error), error.status, error.headers)

        app.add_exception_handler(GatewayError, explain)
        return app

    async def read(self, request: Request) -> dict[str, Any]:
        body = await read_body(request)
        self.requests.append(Seen(request.url.path, dict(request.headers), body))
        return body

    def find(self, name: str) -> Model:
        if name not in self.models:
            raise GatewayError(404, f"model: {name}", error_type="not_found_error")
        return self.models[name]

    def answer(self, body: dict[str, Any], wire: WireFormat) -> tuple[Exchange, ModelRequest]:
        request = wire.parse(body)
        model = self.find(request.model)
        check_request(request, model)
        assert model.respond is not None
        return finish_exchange(model, request, model.respond(request)), request

    async def complete(self, http: Request, wire: WireFormat) -> Response:
        exchange, _ = self.answer(await self.read(http), wire)
        return await send(exchange, wire)


def catalogue(models: Iterable[Model]) -> dict[str, Model]:
    return {model.id: model for model in models}


def bearer(request: Request) -> str:
    return request.headers.get("authorization", "").removeprefix("Bearer ").strip()
