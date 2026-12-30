"""Signing in with a token from Microsoft Entra ID, for an application (client credentials).

Two ways that need more than a secret are not here: signing in as a person with a device code,
and managed identities, which exist only on Azure's own machines. Either would be one more issuer.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.x509 import load_pem_x509_certificate

from dobby.contract import EntraCloud, GatewaySignInWrite
from dobby.core.errors import Invalid
from dobby.core.ids import new_id

from .base import Refusal, Stored
from .jwt import encoded, read_private_key, signed
from .tokens import Question

# Nobody can enter another address for these: the secret goes there.
_LOGINS = {
    EntraCloud.PUBLIC: "https://login.microsoftonline.com",
    EntraCloud.US_GOVERNMENT: "https://login.microsoftonline.us",
    EntraCloud.CHINA: "https://login.partner.microsoftonline.cn",
}
_STATEMENT = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
_STATEMENT_LASTS = 300  # seconds
_DEFAULT = "/.default"
SECRET, PRIVATE_KEY = "client_secret", "private_key"

_TENANT = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*")
_ANY_TENANT = ("common", "organizations", "consumers")
_CLIENT = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)
_BLOCK = re.compile(r"-----BEGIN ([A-Z ]+)-----.+?-----END \1-----", re.DOTALL)
_CODE = re.compile(r"AADSTS(\d+)")

_MEANS = {
    7000215: "The client secret is wrong. Enter the secret's value, not its id",
    7000222: "The client secret has ended. Create a new one in Entra and enter it",
    700016: "There is no application with this application id in this tenant. Check both fields",
    7000112: "The application is disabled in Entra",
    90002: "There is no such tenant. Check the tenant id, and the cloud",
    900023: "The tenant id is neither an id nor a domain name of a tenant",
    65001: "The application has not been given consent for this scope. An administrator of the "
    "tenant has to grant it",
    501051: "The application has no role at the gateway. An administrator has to assign it one of "
    "the gateway's app roles",
    500011: "The scope names something that this tenant does not know. Check the scope: it is the "
    "application id URI of the gateway, followed by /.default",
    70011: "The scope is not valid. It is the application id URI of the gateway, followed by "
    "/.default",
    1002012: "The scope is not valid. For an application it has to end in /.default",
    700027: "The certificate does not match one that is registered for the application. Check the "
    "certificate",
    700024: "The signed statement was not valid at this time. The clock of this computer may be "
    "wrong",
}


def read(write: GatewaySignInWrite, _: str) -> Stored:
    tenant, client = write.tenant_id.strip(), write.client_id.strip()
    if not _TENANT.fullmatch(tenant):
        raise Invalid("Enter the tenant id: the directory (tenant) id, or its domain name.")
    if tenant.lower() in _ANY_TENANT:
        raise Invalid(f'"{tenant}" is no tenant of its own. Enter the id of yours.')
    if not _CLIENT.fullmatch(client):
        raise Invalid("Enter the application (client) id, which looks like 00001111-aaaa-2222-….")
    public: dict[str, Any] = {
        "cloud": write.cloud.value,
        "tenant_id": tenant,
        "client_id": client,
        "scope": full_scope(write.scope),
    }
    secrets: dict[str, str | None] = {SECRET: write.client_secret, PRIVATE_KEY: None}
    if write.certificate:
        key, public["thumbprint"] = _read_certificate(write.certificate)
        secrets = {SECRET: "", PRIVATE_KEY: key}
    elif write.client_secret:
        secrets[PRIVATE_KEY] = ""
    return Stored(public, secrets, sent_to=_LOGINS[write.cloud])


def full_scope(entered: str) -> str:
    """An application always asks for `/.default`, which people leave out."""
    scope = entered.strip()
    if not scope:
        raise Invalid(
            "Enter the scope: the application id URI of the gateway, such as api://<id>/.default."
        )
    if len(scope.split()) > 1:
        raise Invalid("Enter one scope only. Entra gives a token for one gateway at a time.")
    return scope if scope.endswith(_DEFAULT) else f"{scope.removesuffix('/')}{_DEFAULT}"


def _read_certificate(pem: str) -> tuple[str, str]:
    """The private key, and the thumbprint by which Entra finds the certificate."""
    blocks = [(match[1], match[0]) for match in _BLOCK.finditer(pem)]
    key = next((text for name, text in blocks if name.endswith("PRIVATE KEY")), None)
    chain = [text for name, text in blocks if name == "CERTIFICATE"]
    if key is None or not chain:
        raise Invalid(
            "Paste the private key and the certificate together, both in PEM form: one begins "
            "with -----BEGIN PRIVATE KEY-----, the other with -----BEGIN CERTIFICATE-----."
        )
    try:
        private = read_private_key(key)
        certificates = [load_pem_x509_certificate(text.encode()) for text in chain]
    except ValueError as error:
        said = str(error) if str(error).startswith("The private key") else ""
        raise Invalid(said or "The certificate cannot be read. Paste all of it.") from error
    # Those of the issuers may stand beside it.
    own = (each for each in certificates if each.public_key() == private.public_key())
    if (certificate := next(own, None)) is None:
        raise Invalid("The private key does not belong to this certificate.")
    return key, encoded(certificate.fingerprint(SHA256()))


@dataclass(frozen=True)
class EntraIssuer:
    cloud: EntraCloud
    tenant_id: str
    client_id: str
    scope: str
    now: Callable[[], datetime]
    client_secret: str = field(default="", repr=False)
    private_key: str = field(default="", repr=False)
    thumbprint: str = ""
    name: str = "Microsoft Entra ID"

    def secrets(self) -> tuple[str, ...]:
        return tuple(filter(None, (self.client_secret, self.private_key)))

    def questions(self) -> list[Question]:
        url = f"{_LOGINS[self.cloud]}/{self.tenant_id}/oauth2/v2.0/token"
        form = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "scope": self.scope,
        }
        if self.private_key:
            form |= {
                "client_assertion_type": _STATEMENT,
                "client_assertion": self._statement(url),
            }
        else:
            form["client_secret"] = self.client_secret
        return [Question(url, form)]

    def _statement(self, url: str) -> str:
        at = int(self.now().timestamp())
        header = {"alg": "PS256", "typ": "JWT", "x5t#S256": self.thumbprint}
        claims = {
            "aud": url,
            "iss": self.client_id,
            "sub": self.client_id,
            "jti": new_id("jti"),
            "nbf": at,
            "iat": at,
            "exp": at + _STATEMENT_LASTS,
        }
        return signed(self.private_key, header, claims)

    def explain(self, answer: Mapping[str, Any]) -> str:
        said = str(answer.get("error_description") or answer.get("error"))
        codes = [int(code) for code in _CODE.findall(said)]
        stated = answer.get("error_codes")
        codes += (
            [code for code in stated if isinstance(code, int)] if isinstance(stated, list) else []
        )
        for code in codes:
            if code in _MEANS:
                return f"Microsoft Entra ID gave no token: {_MEANS[code]}. (AADSTS{code})"
        first = said.partition("Trace ID")[0].strip()[:300]
        return f"Microsoft Entra ID gave no token. It says: “{first}”"

    def refusal(self, gateway: str) -> Refusal:
        audience = self.scope.removesuffix(_DEFAULT)
        return Refusal(
            unknown=f"{gateway} refused a token that Microsoft Entra ID had just given. The "
            f"token is good, but it is meant for “{audience}”: check that the gateway expects "
            "this audience, and correct the scope if not.",
            forbidden=f"{gateway} accepted the token of Microsoft Entra ID, but the application "
            "lacks the role or permission to use",
        )
