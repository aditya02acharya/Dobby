"""Serve one imitation: `python -m mock_gateway.providers anthropic 9100`.

`company` takes only tokens, which it gives itself at /oauth/token.
"""

import sys

import uvicorn
from fastapi import FastAPI

from . import anthropic, azure, bedrock, google, tokens
from .company import Company


def _company() -> FastAPI:
    server = tokens.TokenServer()
    app = Company(server, audience="models").app()
    app.include_router(server.app().router)
    return app


APPS = {
    "anthropic": (lambda: anthropic.Anthropic().app(), f"key {anthropic.KEY}"),
    "azure": (lambda: azure.Azure().app(), f"key {azure.KEY}, deployment {azure.DEPLOYMENT}"),
    "bedrock": (
        lambda: bedrock.Bedrock().app(),
        f"key {bedrock.API_KEY}, or {bedrock.KEY_ID} with {bedrock.SECRET} in {bedrock.REGION}",
    ),
    "company": (_company, f"client {tokens.CLIENT}, secret {tokens.SECRET}, audience models"),
    "gemini": (lambda: google.Google().app(), f"key {google.KEY}"),
}


def main() -> None:
    name, port = [*sys.argv[1:], "", "9100"][:2]
    if name not in APPS:
        sys.exit(f"Name one of: {', '.join(APPS)}")
    make, sign_in = APPS[name]
    print(f"{name} on port {port}. Sign in with {sign_in}")
    uvicorn.run(make(), host="127.0.0.1", port=int(port), log_level="warning")


if __name__ == "__main__":
    main()
