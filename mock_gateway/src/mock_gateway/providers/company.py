"""A company's own gateway, such as Azure API Management: tokens instead of keys."""

from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response

from ..errors import GatewayError
from ..model import Model
from ..scenarios.plain import plain
from ..wires import CHAT
from .service import Service, bearer, catalogue
from .tokens import AUDIENCE, TokenServer

SUBSCRIPTION = "Ocp-Apim-Subscription-Key"


@dataclass
class Company:
    tokens: TokenServer
    audience: str = AUDIENCE
    subscription_key: str = ""  # that has to come with the token, when there is one
    without_role: bool = False
    refused: int = 0
    service: Service = field(init=False)

    def __post_init__(self) -> None:
        model = Model("company/gpt", "Company GPT", "", plain)
        self.service = Service("Company", GatewayError.body, catalogue([model]))

    def app(self) -> FastAPI:
        app = self.service.app()
        app.add_api_route("/v1/models", self.models, methods=["GET"])
        app.add_api_route("/v1/chat/completions", self.chat, methods=["POST"])
        return app

    async def models(self, request: Request) -> dict[str, Any]:
        self._check(request)
        return {"data": [model.card() for model in self.service.models.values()]}

    async def chat(self, request: Request) -> Response:
        self._check(request)
        return await self.service.complete(request, CHAT)

    def _check(self, request: Request) -> None:
        if request.headers.get(SUBSCRIPTION, "") != self.subscription_key:
            raise GatewayError(401, "Access denied due to missing subscription key.")
        token = bearer(request)
        if not self.tokens.accepts(token, self.audience):
            self.refused += 1
            raise GatewayError(401, f"Unauthorized. The access token {token} is not valid.")
        if self.without_role:
            raise GatewayError(403, "The caller has none of the required roles.")
