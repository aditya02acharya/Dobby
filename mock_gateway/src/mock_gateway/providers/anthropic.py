"""The Messages API of Anthropic, with a key, a list of models, thinking and prompt caching."""

from dataclasses import replace
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response

from ..delivery import send
from ..errors import GatewayError, bad_request
from ..model import Model
from ..render_messages import messages_error
from ..reply import Reply
from ..request import ModelRequest
from ..scenarios.plain import plain
from ..wires import MESSAGES
from .service import Service, bearer, catalogue
from .thinking import PromptCache, check_thoughts, seal

KEY = "sk-ant-api03-imitation-0001"
THOUGHT = "Considering what was asked."
THINKER, OLDER, SIMPLE = "claude-mock-thinker", "claude-mock-older", "claude-mock-simple"


def _refuse(_: ModelRequest) -> Reply:
    raise GatewayError(529, "Overloaded")


def _models() -> list[Model]:
    def model(name: str, respond: Any = plain, **more: Any) -> Model:
        return Model(name, name, "", respond, price=None, vision=True, wires=("messages",), **more)

    return [
        model(THINKER, reasoning=True),
        model(OLDER, reasoning=True),
        model(SIMPLE),
        model("claude-mock-overloaded", _refuse),
        model(
            "claude-mock-breaks",
            lambda _: Reply(text="The beginning of an answer").delivered(ending="error"),
        ),
        model("claude-mock-refuses", lambda _: Reply(text="I ", finish="refusal")),
        model("claude-mock-full", lambda _: Reply("Half", finish="model_context_window_exceeded")),
        model("claude-mock-misfit", lambda _: Reply("{", finish="schema_enforcement_failed")),
    ]


class MessagesService(Service):
    """Also what Bedrock and Foundry serve for Claude, each behind its own way to sign in."""

    def __init__(self, title: str, models: list[Model] | None = None) -> None:
        super().__init__(title, messages_error, catalogue(models or _models()))
        self.cache = PromptCache()
        self.dropped: list[str] = []  # thoughts that did not fit any more

    async def messages(self, http: Request) -> Response:
        body = await self.read(http)
        if "anthropic-version" not in http.headers:
            raise bad_request("anthropic-version: header is required")
        exchange, request = self.answer(body, MESSAGES)
        thinks = request.model in (THINKER, OLDER)
        if request.model == THINKER and request.tool_choice.mode == "required":
            raise bad_request(
                'tool_choice: type "tool" and "any" are not supported for this model.'
            )
        beta = http.headers.get("anthropic-beta", "")
        self.dropped += check_thoughts(body, beta, binds=request.model == THINKER)
        read, written = self.cache.use(body)
        prompt = max(exchange.usage.prompt, read + written)
        usage = replace(exchange.usage, prompt=prompt, cache_read=read, cache_written=written)
        reply = exchange.reply
        if thinks and (request.model == THINKER or body.get("thinking")):
            reply = replace(reply, reasoning=THOUGHT, sealed=seal(THOUGHT, body))
        return await send(replace(exchange, reply=reply, usage=usage), MESSAGES)


class Anthropic(MessagesService):
    def __init__(self) -> None:
        super().__init__("Anthropic")

    def app(self) -> FastAPI:
        app = super().app()
        app.add_api_route("/v1/messages", self.signed_in, methods=["POST"])
        app.add_api_route("/v1/models", self.list_models, methods=["GET"])
        return app

    async def signed_in(self, http: Request) -> Response:
        self._check_key(http)
        return await self.messages(http)

    async def list_models(self, http: Request, limit: int = 20) -> dict[str, Any]:
        self._check_key(http)
        cards = [_card(model) for model in self.models.values()][:limit]
        return {"data": cards, "has_more": len(cards) < len(self.models), "first_id": None}

    def _check_key(self, http: Request) -> None:
        if (http.headers.get("x-api-key") or bearer(http)) != KEY:
            raise GatewayError(401, "invalid x-api-key")


def _card(model: Model) -> dict[str, Any]:
    def can(supported: bool) -> dict[str, bool]:
        return {"supported": supported}

    kinds = {"adaptive": can(model.reasoning), "enabled": can(False)}
    return {
        "type": "model",
        "id": model.id,
        "display_name": model.name.replace("-", " ").title(),
        "created_at": "2026-12-01T00:00:00Z",
        "max_input_tokens": model.context_tokens,
        "max_tokens": model.max_output_tokens,
        "capabilities": {
            "image_input": can(True),
            "structured_outputs": can(True),
            "effort": can(model.reasoning),
            "thinking": {**can(model.reasoning), "types": kinds},
        },
    }
