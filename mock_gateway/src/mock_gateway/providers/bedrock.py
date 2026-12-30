"""Amazon Bedrock's OpenAI-compatible endpoint (bedrock-mantle): three formats on three paths.

It takes a Bedrock API key, or requests signed with an access key. The signature is worked out
here once more, from the rules AWS publishes, and compared.
"""

import hashlib
import hmac
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import Response

from ..errors import GatewayError
from ..model import Model
from ..scenarios.plain import plain
from ..wires import CHAT, RESPONSES
from .anthropic import MessagesService
from .service import Service, bearer, catalogue

API_KEY = "ABSKaW1pdGF0aW9uLWltaXRhdGlvbi1pbWl0YXRpb24taW1pdGF0aW9u"
KEY_ID, SECRET = "AKIAIMITATION0000001", "imitation/secret+access+key/of+forty+chars"
TEMPORARY_ID, SESSION = "ASIAIMITATION0000001", "imitation-session-token"
REGION, SERVICE = "eu-west-1", "bedrock-mantle"
OPEN, GPT, CLAUDE = "openai.gpt-oss-mock", "openai.gpt-mock", "anthropic.claude-mock"


@dataclass
class Bedrock:
    session_ended: bool = False
    service: Service = field(init=False)
    claude: MessagesService = field(init=False)

    def __post_init__(self) -> None:
        models = [
            Model(OPEN, OPEN, "", plain, price=None, wires=("chat",)),
            Model(GPT, GPT, "", plain, price=None, wires=("responses",)),
        ]
        self.service = Service("Bedrock", GatewayError.body, catalogue(models))
        named = Model(CLAUDE, CLAUDE, "", plain, price=None, vision=True, wires=("messages",))
        self.claude = MessagesService("Claude on Bedrock", [named])

    def app(self) -> FastAPI:
        app = self.service.app()
        app.add_api_route("/v1/models", self.models, methods=["GET"])
        app.add_api_route("/v1/chat/completions", self.chat, methods=["POST"])
        app.add_api_route("/openai/v1/responses", self.responses, methods=["POST"])
        app.add_api_route("/anthropic/v1/messages", self.messages, methods=["POST"])
        return app

    async def models(self, request: Request) -> dict[str, Any]:
        await self._check(request)
        return {"data": [{"id": name, "object": "model"} for name in (OPEN, GPT, CLAUDE)]}

    async def chat(self, request: Request) -> Response:
        await self._check(request)
        return await self.service.complete(request, CHAT)

    async def responses(self, request: Request) -> Response:
        await self._check(request)
        return await self.service.complete(request, RESPONSES)

    async def messages(self, request: Request) -> Response:
        await self._check(request)
        return await self.claude.messages(request)

    async def _check(self, request: Request) -> None:
        given = request.headers.get("authorization", "")
        if not given.startswith("AWS4-HMAC-SHA256 "):
            if bearer(request) != API_KEY:
                raise GatewayError(401, "Invalid bearer token", error_type="authentication_error")
            return
        stated = dict(part.strip().split("=", 1) for part in given.partition(" ")[2].split(","))
        key_id, _, scope = stated["Credential"].partition("/")
        if key_id not in (KEY_ID, TEMPORARY_ID):
            raise GatewayError(
                403,
                "The security token included in the request is invalid.",
                error_type="UnrecognizedClientException",
            )
        if key_id == TEMPORARY_ID and (
            self.session_ended or request.headers.get("x-amz-security-token") != SESSION
        ):
            raise GatewayError(
                403,
                "The security token included in the request is expired",
                error_type="ExpiredTokenException",
            )
        expected = await _signature(request, scope, stated["SignedHeaders"])
        if not hmac.compare_digest(expected, stated["Signature"]):
            raise GatewayError(
                403,
                "The request signature we calculated does not match the signature you provided.",
                error_type="InvalidSignatureException",
            )


async def _signature(request: Request, scope: str, signed: str) -> str:
    day, region, service, _ = scope.split("/")
    at = request.headers["x-amz-date"]
    if (region, service) != (REGION, SERVICE) or not at.startswith(day):
        return "wrong scope"
    if "host" not in signed or "x-amz-date" not in signed:
        return "too little is signed"
    headers = "".join(f"{name}:{request.headers[name].strip()}\n" for name in signed.split(";"))
    query = "&".join(
        f"{quote(name, safe='~')}={quote(value, safe='~')}"
        for name, value in sorted(request.query_params.multi_items())
    )
    path = quote(request.scope["raw_path"].decode().partition("?")[0], safe="/~")
    content = hashlib.sha256(await request.body()).hexdigest()
    canonical = "\n".join((request.method, path, query, headers, signed, content))
    text = "\n".join(
        ("AWS4-HMAC-SHA256", at, scope, hashlib.sha256(canonical.encode()).hexdigest())
    )
    key = f"AWS4{SECRET}".encode()
    for part in (day, region, service, "aws4_request"):
        key = hmac.digest(key, part.encode(), "sha256")
    return hmac.digest(key, text.encode(), "sha256").hex()
