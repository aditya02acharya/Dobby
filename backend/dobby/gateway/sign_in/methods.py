"""The ways to sign in, by name: how each is read from what a person entered, and made again."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from dobby.contract import EntraCloud, GatewaySignInWrite, SignInMethod

from . import aws, entra, google, oauth
from .aws import AwsSignIn, Signature
from .base import SignIn, Stored
from .tokens import Issuer


@dataclass(frozen=True)
class Method:
    read: Callable[[GatewaySignInWrite, str], Stored]  # what was entered, and the address
    needs: tuple[str, ...]  # one of these secrets has to be there
    missing: str  # what to say when it is not


METHODS: dict[SignInMethod, Method] = {
    SignInMethod.AWS: Method(aws.read, (aws.SECRET,), "Enter the secret access key."),
    SignInMethod.GOOGLE: Method(
        google.read, (google.PRIVATE_KEY,), "Paste the JSON file of the service account."
    ),
    SignInMethod.ENTRA: Method(
        entra.read,
        (entra.SECRET, entra.PRIVATE_KEY),
        "Enter the client secret, or a certificate with its private key.",
    ),
    SignInMethod.OAUTH: Method(oauth.read, (oauth.SECRET,), "Enter the client secret."),
}


def make_signature(
    public: Mapping[str, Any],
    secrets: Mapping[str, str],
    service: str,
    now: Callable[[], datetime],
) -> SignIn:
    signature = Signature(
        key_id=public["access_key_id"],
        secret=secrets.get(aws.SECRET, ""),
        session=secrets.get(aws.SESSION, ""),
        region=public["region"],
        service=service,
        now=now,
    )
    return AwsSignIn(signature)


def make_issuer(
    method: SignInMethod,
    public: Mapping[str, Any],
    secrets: Mapping[str, str],
    now: Callable[[], datetime],
) -> Issuer:
    match method:
        case SignInMethod.GOOGLE:
            return google.GoogleIssuer(
                public["account"], public["key_id"], secrets[google.PRIVATE_KEY], now
            )
        case SignInMethod.ENTRA:
            return entra.EntraIssuer(
                cloud=EntraCloud(public["cloud"]),
                tenant_id=public["tenant_id"],
                client_id=public["client_id"],
                scope=public["scope"],
                now=now,
                client_secret=secrets.get(entra.SECRET, ""),
                private_key=secrets.get(entra.PRIVATE_KEY, ""),
                thumbprint=public.get("thumbprint", ""),
            )
        case _:
            return oauth.OAuthIssuer(
                token_url=public["token_url"],
                client_id=public["client_id"],
                client_secret=secrets[oauth.SECRET],
                scope=public["scope"],
                audience=public["audience"],
            )
