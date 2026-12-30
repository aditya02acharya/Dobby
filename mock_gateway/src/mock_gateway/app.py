"""The HTTP application."""

import json
from collections.abc import AsyncGenerator, Iterable
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from .catalogue import Catalogue
from .delivery import send, send_when_ready
from .errors import GatewayError, bad_request
from .exchange import Exchange, finish_exchange
from .fixture_web.routes import serve_fixture_web
from .mail import start_mail_server
from .model import Model
from .relay.waiting import Relay
from .rules import check_request
from .settings import Settings
from .wires import CHAT, RESPONSES, WireFormat

KEY_LIMIT_USD = Decimal(100)
REJECTED_KEY = "invalid"  # lets a client test how it handles a bad key


def create_app(settings: Settings | None = None, extra_models: Iterable[Model] = ()) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def with_mail(_: FastAPI) -> AsyncGenerator[None]:
        if not settings.mail_port:
            yield
            return
        async with await start_mail_server(settings.host, settings.mail_port):
            yield

    app = FastAPI(title="Mock gateway", lifespan=with_mail)
    app.add_exception_handler(GatewayError, _error_response)
    app.add_exception_handler(Exception, _own_fault)
    app.include_router(Gateway(settings, extra_models).router())
    serve_fixture_web(app, settings)
    return app


class Gateway:
    def __init__(self, settings: Settings, extra_models: Iterable[Model]) -> None:
        self.settings = settings
        self.catalogue = Catalogue(settings, extra_models)
        self.relay = Relay(settings)
        self.spent = Decimal(0)

    def router(self) -> APIRouter:
        router = APIRouter()
        router.add_api_route("/health", self.health, methods=["GET"])
        router.add_api_route("/v1/key", self.key, methods=["GET"])
        router.add_api_route("/v1/models", self.models, methods=["GET"])
        router.add_api_route("/v1/chat/completions", self.chat, methods=["POST"])
        router.add_api_route("/v1/responses", self.responses, methods=["POST"])
        return router

    async def health(self) -> dict[str, str]:
        return {"status": "ok"}

    async def models(self) -> dict[str, Any]:
        """Public, as on OpenRouter: listing models says nothing about the key."""
        return {"object": "list", "data": self.catalogue.cards()}

    async def key(self, request: Request) -> dict[str, Any]:
        self._check_key(request)
        return {
            "data": {
                "label": "mock key",
                "limit": float(KEY_LIMIT_USD),
                "limit_remaining": float(KEY_LIMIT_USD - self.spent),
                "limit_reset": None,
                "usage": float(self.spent),
                "is_free_tier": False,
                "rate_limit": {"requests": -1, "interval": "10s", "note": "Not enforced."},
            }
        }

    async def chat(self, request: Request) -> Response:
        return await self._complete(request, CHAT)

    async def responses(self, request: Request) -> Response:
        return await self._complete(request, RESPONSES)

    async def _complete(self, http: Request, wire: WireFormat) -> Response:
        self._check_key(http)
        request = wire.parse(await json_object(http))
        model = self.catalogue.find(request.model)
        check_request(request, model)
        if model.respond is None:
            waiting = self.relay.ask(model, request, self._record)
            return send_when_ready(waiting, wire, stream=request.stream)
        exchange = finish_exchange(model, request, model.respond(request))
        self._record(exchange)
        return await send(exchange, wire)

    def _record(self, exchange: Exchange) -> None:
        self.spent += exchange.usage.cost or 0

    def _check_key(self, request: Request) -> None:
        given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        expected = self.settings.api_key
        if given == REJECTED_KEY or (expected and given != expected):
            raise GatewayError(401, "Invalid API key.", error_type="authentication")


async def json_object(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
        # Half of a surrogate pair is legal in a JSON escape but is not text.
        json.dumps(body, ensure_ascii=False).encode()
    except ValueError as error:
        raise bad_request(f"The request body is not valid JSON: {error}") from error
    if not isinstance(body, dict):
        raise bad_request("The request body must be a JSON object.")
    return body


async def _error_response(request: Request, error: Exception) -> Response:
    assert isinstance(error, GatewayError)
    return JSONResponse(error.body(), status_code=error.status, headers=error.headers)


async def _own_fault(request: Request, error: Exception) -> Response:
    """Usually a scenario that does not fit the request. The traceback is still logged."""
    message = f"The mock gateway itself failed: {type(error).__name__}: {error}"
    return await _error_response(request, GatewayError(500, message, error_type="mock_failure"))
