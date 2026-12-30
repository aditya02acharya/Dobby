"""Signing in with a token from any OAuth 2.0 server that gives one for client credentials."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus, urlsplit

from dobby.contract import GatewaySignInWrite
from dobby.core.errors import Invalid
from dobby.gateway.addresses import is_nearby

from .base import Refusal, Stored
from .tokens import Question

SECRET = "client_secret"  # noqa: S105 - the name of the field


def read(write: GatewaySignInWrite, _: str) -> Stored:
    url = write.token_url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise Invalid(
            "Enter the whole address of the token endpoint, such as "
            "https://login.example.com/oauth2/token."
        )
    if parts.username or parts.password or parts.query or parts.fragment:
        raise Invalid("The address of the token endpoint may hold no credential and no query.")
    if parts.scheme == "http" and not is_nearby(parts.netloc):
        raise Invalid("The token endpoint must begin with https://, because a secret goes there.")
    if not write.client_id.strip():
        raise Invalid("Enter the client id.")
    public = {
        "token_url": url,
        "client_id": write.client_id.strip(),
        "scope": write.scope.strip(),
        "audience": write.audience.strip(),
    }
    return Stored(public, {SECRET: write.client_secret}, sent_to=url)


@dataclass(frozen=True)
class OAuthIssuer:
    token_url: str
    client_id: str
    client_secret: str = field(repr=False)
    scope: str = ""
    audience: str = ""

    @property
    def name(self) -> str:
        return f"The token server {urlsplit(self.token_url).netloc}"

    def secrets(self) -> tuple[str, ...]:
        return (self.client_secret,)

    def questions(self) -> list[Question]:
        """Every server has to take the secret in a header (RFC 6749, 2.3.1). Yet some are set up
        to take it only in the form."""
        wanted = {
            "grant_type": "client_credentials",
            "scope": self.scope,
            "audience": self.audience,
        }
        form = {name: value for name, value in wanted.items() if value}
        client = {"client_id": self.client_id, "client_secret": self.client_secret}
        encoded = quote_plus(self.client_id), quote_plus(self.client_secret)
        return [
            Question(self.token_url, form, basic=encoded),
            Question(self.token_url, form | client),
        ]

    def explain(self, answer: Mapping[str, Any]) -> str:
        code = str(answer.get("error"))
        look = {
            "invalid_client": "Check the client id and the client secret",
            "unauthorized_client": "This client may not sign in by itself (client credentials)",
            "invalid_scope": "Check the scope",
        }.get(code, "Check the client id, the secret, the scope and the audience")
        said = str(answer.get("error_description") or code)[:300]
        return f"{self.name} gave no token. {look}. It says: “{said}”"

    def refusal(self, gateway: str) -> Refusal:
        return Refusal(
            unknown=f"{gateway} refused a token that {self.name[0].lower()}{self.name[1:]} had "
            "just given. The token is good, so check the scope and the audience.",
            forbidden=f"{gateway} knows this client, but it does not have the right to use",
        )
