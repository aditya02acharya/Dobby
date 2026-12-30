"""Servers that give access tokens: Microsoft Entra ID, Google and any other OAuth 2.0 server.

Tokens end after `lifetime` seconds by `now`, which a test may move. `down`, `slow` and
`withdraw_all` imitate a bad day.
"""

import asyncio
import base64
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote_plus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
SECRET = "Abc8Q~imitation-secret-of-forty-characters"
ENDED_SECRET = "Old8Q~imitation-secret-that-has-ended-0000"
AUDIENCE = "api://company-gateway"
STATEMENT = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
JWT_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"

Claims = dict[str, Any]


@dataclass
class TokenServer:
    lifetime: float = 3_600
    now: Callable[[], float] = time.monotonic
    down: int = 0  # an HTTP status that every request gets
    slow: float = 0  # seconds
    tenants: dict[str, dict[str, str]] = field(default_factory=lambda: {TENANT: {CLIENT: SECRET}})
    audiences: set[str] = field(default_factory=lambda: {AUDIENCE, "https://ai.azure.com"})
    check_statement: Callable[[str], bool] = lambda _: True  # whether it is signed as it should be
    secret_in: str = "either"  # where OAuth clients have to put it: "header", "form" or "either"
    asked: int = 0
    forms: list[dict[str, str]] = field(default_factory=list)
    _issued: dict[str, tuple[str, float]] = field(default_factory=dict)

    def app(self) -> FastAPI:
        app = FastAPI(title="Token servers")
        app.add_api_route("/{tenant}/oauth2/v2.0/token", self.entra, methods=["POST"])
        app.add_api_route("/token", self.google, methods=["POST"])
        app.add_api_route("/oauth/token", self.oauth, methods=["POST"])
        return app

    def accepts(self, token: str, audience: str) -> bool:
        meant_for, until = self._issued.get(token, ("", 0.0))
        return meant_for == audience and self.now() < until

    def withdraw_all(self) -> None:
        self._issued.clear()

    async def entra(self, tenant: str, request: Request) -> Response:
        form = await self._read(request)
        if self.down:
            return JSONResponse({"error": "temporarily_unavailable"}, self.down)
        clients, scope = self.tenants.get(tenant), form.get("scope", "")
        known = (clients or {}).get(form.get("client_id", ""))
        if clients is None:
            return _aadsts(90002, "invalid_request", f"Tenant '{tenant}' not found.")
        if known is None:
            return _aadsts(700016, "unauthorized_client", "Application was not found.")
        if statement := form.get("client_assertion"):
            claims = read_claims(statement)
            right = str(claims.get("aud", "")).endswith(f"/{tenant}/oauth2/v2.0/token")
            typed = form.get("client_assertion_type") == STATEMENT
            if not (right and typed and self.check_statement(statement)):
                return _aadsts(700027, "invalid_client", "The key was not found.")
        elif form.get("client_secret") == ENDED_SECRET:
            return _aadsts(7000222, "invalid_client", "The client secret keys are expired.")
        elif form.get("client_secret") != known:
            return _aadsts(7000215, "invalid_client", "Invalid client secret provided.")
        if not scope.endswith("/.default"):
            return _aadsts(1002012, "invalid_scope", "The scope is not valid.")
        if (audience := scope.removesuffix("/.default")) not in self.audiences:
            return _aadsts(500011, "invalid_resource", f"Resource {audience} was not found.")
        return self._give(audience)

    async def google(self, request: Request) -> Response:
        form = await self._read(request)
        if self.down:
            return Response("<html>Error</html>", self.down)
        claims = read_claims(form.get("assertion", ""))
        lasts = claims.get("exp", 0) - claims.get("iat", 0)
        good = form.get("grant_type") == JWT_GRANT and 0 < lasts <= 3_600 and claims.get("iss")
        if not good or not self.check_statement(form["assertion"]):
            said = {"error": "invalid_grant", "error_description": "Invalid JWT Signature."}
            return JSONResponse(said, 400)
        return self._give(str(claims.get("scope")))

    async def oauth(self, request: Request) -> Response:
        form = await self._read(request)
        if self.down:
            return Response(status_code=self.down)
        given = (form.get("client_id"), form.get("client_secret"))
        in_header = request.headers.get("authorization", "").removeprefix("Basic ")
        if self.secret_in in ("header", "either") and in_header:
            name, _, secret = base64.b64decode(in_header).decode().partition(":")
            given = (unquote_plus(name), unquote_plus(secret))
        elif self.secret_in == "header":
            given = (None, None)
        if given != (CLIENT, SECRET):
            return JSONResponse({"error": "invalid_client"}, 401)
        return self._give(form.get("audience") or form.get("scope", ""))

    async def _read(self, request: Request) -> dict[str, str]:
        self.asked += 1
        await asyncio.sleep(self.slow)
        fields = parse_qs((await request.body()).decode())
        form = {name: values[0] for name, values in fields.items()}
        self.forms.append(form)
        return form

    def _give(self, audience: str) -> Response:
        token = f"eyJ0eXAi.{secrets.token_urlsafe(24)}.{secrets.token_urlsafe(24)}"
        self._issued[token] = (audience, self.now() + self.lifetime)
        seconds = int(self.lifetime)
        return JSONResponse({"token_type": "Bearer", "expires_in": seconds, "access_token": token})


def read_claims(statement: str) -> Claims:
    """What a JSON web token says, without looking at its signature."""
    try:
        part = statement.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except IndexError, ValueError:
        return {}
    return claims if isinstance(claims, dict) else {}


def _aadsts(code: int, error: str, message: str) -> Response:
    trace = "Trace ID: 0000aaaa Correlation ID: aaaa0000 Timestamp: 2026-12-30 09:00:00Z"
    body = {
        "error": error,
        "error_description": f"AADSTS{code}: {message} {trace}",
        "error_codes": [code],
    }
    return JSONResponse(body, 401 if error == "invalid_client" else 400)
