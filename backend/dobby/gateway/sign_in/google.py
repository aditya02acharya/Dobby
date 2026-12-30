"""Signing in to Google Cloud with a service account.

Its JSON file holds a private key. With it Dobby signs a short statement, and Google gives an
access token for that. The key itself is never sent anywhere.
"""

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from dobby.contract import GatewaySignInWrite
from dobby.core.errors import Invalid

from .base import Refusal, Stored
from .jwt import read_private_key, signed
from .tokens import Question

# The file names this address too. It is not taken from there: a file that somebody else wrote
# could send the signed statement elsewhere.
_TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 - an address
_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
_GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"
_STATEMENT_LASTS = 3_600  # seconds, the most that Google allows
PRIVATE_KEY = "private_key"
_ABOUT_TIME = re.compile(r"\b(iat|exp)\b")


def read_file(text: str) -> dict[str, str]:
    """The parts of a service account's file. Raises Invalid for anything else."""
    try:
        content = json.loads(text)
    except ValueError as error:
        raise Invalid(
            "This is not the JSON file of a service account. Paste all of the file, from { to }."
        ) from error
    kind = content.get("type") if isinstance(content, dict) else None
    if kind == "authorized_user":
        raise Invalid(
            "This file belongs to a person's own sign-in with gcloud. Dobby needs the JSON key of "
            "a service account: Google Cloud console, IAM, Service accounts, Keys."
        )
    if kind != "service_account":
        raise Invalid("This is not the JSON key of a service account.")
    names = ("client_email", PRIVATE_KEY, "private_key_id", "project_id")
    parts = {name: str(content.get(name) or "") for name in names}
    if not parts["client_email"] or not parts[PRIVATE_KEY]:
        raise Invalid("The service account's file lacks its address or its private key.")
    return parts


def read(write: GatewaySignInWrite, _: str) -> Stored:
    if write.service_account is None:
        return Stored(public={}, secrets={PRIVATE_KEY: None}, sent_to=_TOKEN_URL)
    parts = read_file(write.service_account)
    try:
        read_private_key(parts[PRIVATE_KEY])
    except ValueError as error:
        raise Invalid(str(error)) from error
    public = {
        "account": parts["client_email"],
        "key_id": parts["private_key_id"],
        "project": parts["project_id"],
    }
    return Stored(public, {PRIVATE_KEY: parts[PRIVATE_KEY]}, sent_to=_TOKEN_URL)


@dataclass(frozen=True)
class GoogleIssuer:
    account: str
    key_id: str
    private_key: str = field(repr=False)
    now: Callable[[], datetime]
    name: str = "Google"

    def secrets(self) -> tuple[str, ...]:
        return (self.private_key,)

    def questions(self) -> list[Question]:
        at = int(self.now().timestamp())
        claims = {
            "iss": self.account,
            "scope": _SCOPE,
            "aud": _TOKEN_URL,
            "iat": at,
            "exp": at + _STATEMENT_LASTS,
        }
        header = {"alg": "RS256", "typ": "JWT", "kid": self.key_id}
        statement = signed(self.private_key, header, claims)
        return [Question(_TOKEN_URL, {"grant_type": _GRANT, "assertion": statement})]

    def explain(self, answer: Mapping[str, Any]) -> str:
        said = str(answer.get("error_description") or answer.get("error"))[:300]
        look = "The key may have been deleted, or the service account disabled"
        if _ABOUT_TIME.search(said):
            look = "The clock of this computer may be wrong"
        return f"Google gave no token to {self.account}. {look}. Google says: “{said}”"

    def refusal(self, gateway: str) -> Refusal:
        return Refusal(
            unknown=f"{gateway} refused the token that Google had just given to {self.account}. "
            "Check that the address names the project of this service account.",
            forbidden=f"{gateway} knows the service account {self.account}, but it lacks a role "
            'such as "Vertex AI User" in this project, or may not use',
        )
