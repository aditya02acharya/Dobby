"""Azure OpenAI and Microsoft Foundry: deployments, a content filter, and Claude beside them."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response, StreamingResponse

from ..errors import GatewayError
from ..model import Model
from ..render_chat import chat_stream
from ..reply import Reply
from ..request import ModelRequest
from ..scenarios.plain import plain
from ..wires import CHAT, RESPONSES
from .anthropic import SIMPLE, MessagesService
from .service import Service, bearer, catalogue
from .tokens import TokenServer

KEY = "0123456789abcdef0123456789abcdef"
DEPLOYMENT, CLAUDE = "my-gpt", "claude-of-mine"
FORBIDDEN, HALF_FORBIDDEN = "FORBIDDEN QUESTION", "FORBIDDEN ANSWER"
AUDIENCE = "https://ai.azure.com"


class _Filtered(GatewayError):
    def body(self) -> dict[str, Any]:
        result = {
            "hate": {"filtered": False, "severity": "safe"},
            "self_harm": {"filtered": True, "severity": "medium"},
        }
        inner = {"code": "ResponsibleAIPolicyViolation", "content_filter_result": result}
        said = {"message": self.message, "type": None, "param": "prompt", "code": "content_filter"}
        return {"error": {**said, "status": 400, "innererror": inner}}


def _respond(request: ModelRequest) -> Reply:
    if FORBIDDEN in request.last_user:
        raise _Filtered(400, "The response was filtered due to the prompt triggering a policy.")
    if HALF_FORBIDDEN in request.last_user:
        return Reply("This much and", finish="content_filter")
    return plain(request)


def _error(error: GatewayError) -> dict[str, Any]:
    if error.status == 404:
        said = "The API deployment for this resource does not exist."
        return {"error": {"code": "DeploymentNotFound", "message": said}}
    return error.body()


@dataclass
class Azure:
    tokens: TokenServer | None = None
    service: Service = field(init=False)
    claude: MessagesService = field(init=False)

    def __post_init__(self) -> None:
        models = [Model(DEPLOYMENT, DEPLOYMENT, "", _respond, price=None)]
        self.service = Service("Azure", _error, catalogue(models))
        named = Model(CLAUDE, SIMPLE, "", plain, price=None, vision=True, wires=("messages",))
        self.claude = MessagesService("Foundry", [named])

    def app(self) -> FastAPI:
        app = self.service.app()
        app.add_api_route("/openai/v1/models", self.models, methods=["GET"])
        app.add_api_route("/openai/v1/chat/completions", self.chat, methods=["POST"])
        app.add_api_route("/openai/v1/responses", self.responses, methods=["POST"])
        app.add_api_route("/anthropic/v1/messages", self.messages, methods=["POST"])
        return app

    async def models(self, request: Request) -> dict[str, Any]:
        """What the company sells, and nothing about what was deployed."""
        self._check(request)
        sold = ("gpt-sold-one", "gpt-sold-two", "text-embedding-3")
        return {"data": [{"id": name, "object": "model"} for name in sold]}

    async def chat(self, request: Request) -> Response:
        self._check(request)
        exchange, _ = self.service.answer(await self.service.read(request), CHAT)
        return StreamingResponse(
            _with_filter_first(chat_stream(exchange)), media_type="text/event-stream"
        )

    async def responses(self, request: Request) -> Response:
        self._check(request)
        return await self.service.complete(request, RESPONSES)

    async def messages(self, request: Request) -> Response:
        self._check(request)
        return await self.claude.messages(request)

    def _check(self, request: Request) -> None:
        if request.url.query:
            raise GatewayError(400, "api-version query parameter is not allowed with /v1 path")
        if request.headers.get("api-key") == KEY:
            return
        if self.tokens and self.tokens.accepts(bearer(request), AUDIENCE):
            return
        raise GatewayError(401, "Access denied due to invalid subscription key.", code="401")


async def _with_filter_first(events: Any) -> AsyncIterator[str]:
    """The stream opens with a verdict on the question, and no answer in it."""
    verdict = {"prompt_index": 0, "content_filter_results": {"hate": {"filtered": False}}}
    opening = {"id": "", "model": "", "choices": [], "prompt_filter_results": [verdict]}
    yield f"data: {json.dumps(opening)}\n\n"
    for event in events:
        yield event
