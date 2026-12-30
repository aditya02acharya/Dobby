"""Gemini in the OpenAI format: with a key, or on Google Cloud with a token."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ..errors import GatewayError, bad_request
from ..model import Model
from ..render_chat import chat_stream
from ..scenarios.plain import plain
from ..wires import CHAT
from .service import Service, bearer, catalogue
from .tokens import TokenServer

KEY = "AIzaImitationImitationImitationImitatio"
MODEL = "gemini-mock"
CLOUD_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
CLOUD_PATH = "/v1/projects/{project}/locations/{location}/endpoints/openapi/chat/completions"
STAND_IN = "skip_thought_signature_validator"


def _error(error: GatewayError) -> list[dict[str, Any]]:
    """Google puts it into a list."""
    status = {400: "INVALID_ARGUMENT", 401: "UNAUTHENTICATED", 403: "PERMISSION_DENIED"}
    said = {
        "code": error.status,
        "message": error.message,
        "status": status.get(error.status, "INTERNAL"),
    }
    return [{"error": said}]


@dataclass
class Google:
    tokens: TokenServer | None = None  # for Google Cloud
    service: Service = field(init=False)

    def __post_init__(self) -> None:
        names = (MODEL, f"google/{MODEL}")
        models = [Model(name, name, "", plain, price=None, vision=True) for name in names]
        self.service = Service("Google", _error, catalogue(models))

    def app(self) -> FastAPI:
        app = self.service.app()
        app.add_api_route("/v1beta/openai/models", self.models, methods=["GET"])
        app.add_api_route("/v1beta/openai/chat/completions", self.with_key, methods=["POST"])
        app.add_api_route(CLOUD_PATH, self.with_token, methods=["POST"])
        return app

    async def models(self, request: Request) -> dict[str, Any]:
        self._check_key(request)
        card = {"id": f"models/{MODEL}", "object": "model", "owned_by": "google"}
        return {"object": "list", "data": [card | {"display_name": "Gemini Mock"}]}

    async def with_key(self, request: Request) -> Response:
        self._check_key(request)
        return await self._chat(request)

    async def with_token(self, request: Request) -> Response:
        if self.tokens is None or not self.tokens.accepts(bearer(request), CLOUD_SCOPE):
            raise GatewayError(401, "Request had invalid authentication credentials.")
        return await self._chat(request)

    def _check_key(self, request: Request) -> None:
        if bearer(request) != KEY:
            raise bad_request("API key not valid. Please pass a valid API key.")

    async def _chat(self, request: Request) -> Response:
        body = await self.service.read(request)
        for index, message in enumerate(body.get("messages", [])):
            _check_signature(message, index)
        exchange, wanted = self.service.answer(body, CHAT)
        if not wanted.stream:
            return JSONResponse(CHAT.body(exchange))
        return StreamingResponse(_signed(chat_stream(exchange)), media_type="text/event-stream")


def _check_signature(message: dict[str, Any], index: int) -> None:
    """The first call of a turn has to bring the signature it was given, and no other has one."""
    calls = message.get("tool_calls") or []
    for position, call in enumerate(calls):
        google = (call.get("extra_content") or {}).get("google") or {}
        signature = google.get("thought_signature")
        right = (_signature(call["id"]), STAND_IN) if position == 0 else (None,)
        if signature not in right:
            raise bad_request(
                f"Function call `{call['function']['name']}` in the {index}. content block is "
                "missing a thought_signature."
            )


def _signature(call_id: str) -> str:
    return sha256(f"thought:{call_id}".encode()).hexdigest()


async def _signed(events: Any) -> AsyncIterator[str]:
    for event in events:
        text = event.removeprefix("data: ").strip()
        chunk = json.loads(text) if text.startswith("{") else {}
        for choice in chunk.get("choices", []):
            for call in choice["delta"].get("tool_calls") or []:
                if call.get("index") == 0 and call.get("id"):
                    thought = {"thought_signature": _signature(call["id"])}
                    call["extra_content"] = {"google": thought}
        yield f"data: {json.dumps(chunk)}\n\n" if chunk else event
