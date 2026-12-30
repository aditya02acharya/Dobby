"""Signing requests with an AWS access key (Signature Version 4).

Written out because it is one page of HMAC, while the package that has it is larger than all of
Dobby. The tests check it against the examples AWS publishes.
"""

import hashlib
import hmac
import re
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from datetime import datetime
from typing import override
from urllib.parse import quote, unquote, urlsplit

import httpx2

from dobby.contract import GatewaySignInWrite
from dobby.core.errors import Invalid

from .base import Refusal, Stored

_ALGORITHM = "AWS4-HMAC-SHA256"
_HOST = re.compile(
    r"(?P<service>bedrock-mantle)\.(?P<region>[a-z0-9-]+)\.api\.aws"
    r"|bedrock-runtime(?:-fips)?\.(?P<runtime_region>[a-z0-9-]+)"
    r"\.(?:amazonaws\.(?:com|com\.cn|eu)|api\.aws)"
)
_REGION = re.compile(r"[a-z]{2,}(-[a-z]+)+-\d")
_KEY_ID = re.compile(r"(AKIA|ASIA)[A-Z0-9]{12,}")
SECRET, SESSION = "secret_access_key", "session_token"


def service_and_region(base_url: str) -> tuple[str, str]:
    """The names a signature needs, as far as the address says them."""
    match = _HOST.fullmatch(urlsplit(base_url).hostname or "")
    if match is None:
        return "", ""
    return match["service"] or "bedrock", match["region"] or match["runtime_region"]


def is_region(text: str) -> bool:
    return bool(_REGION.fullmatch(text))


def read(write: GatewaySignInWrite, base_url: str) -> Stored:
    key_id = write.access_key_id.strip()
    region = service_and_region(base_url)[1] or write.region.strip().lower()
    if not _KEY_ID.fullmatch(key_id):
        raise Invalid("Enter the access key id. It begins with AKIA or ASIA.")
    if not is_region(region):
        raise Invalid('Enter the AWS region, such as "us-east-1".')
    session = write.session_token
    if key_id.startswith("ASIA"):
        if session == "" or (session is None and write.secret_access_key is not None):
            raise Invalid("An access key id that begins with ASIA needs its session token too.")
    else:
        session = ""  # one that was left from a temporary key would spoil every signature
    return Stored(
        public={"access_key_id": key_id, "region": region},
        secrets={SECRET: write.secret_access_key, SESSION: session},
        # A secret belongs to its key id, so a new id needs its own.
        sent_to=f"{region}:{key_id}",
    )


@dataclass(frozen=True)
class Signature(httpx2.Auth):
    key_id: str
    secret: str = field(repr=False)
    session: str = field(repr=False)
    region: str
    service: str
    now: Callable[[], datetime]

    requires_request_body = True

    @override
    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        request.headers.pop("Authorization", None)
        request.headers["X-Amz-Date"] = self.now().strftime("%Y%m%dT%H%M%SZ")
        if self.session:
            request.headers["X-Amz-Security-Token"] = self.session
        request.headers["Authorization"] = self._authorization(request)
        yield request

    def _authorization(self, request: httpx2.Request) -> str:
        at = request.headers["X-Amz-Date"]
        names = sorted(
            name
            for name in request.headers
            if name == "host" or name == "content-type" or name.startswith("x-amz-")
        )
        url = urlsplit(str(request.url))
        lines = [
            request.method,
            _path(url.path),
            _query(url.query),
            *(f"{name}:{' '.join(request.headers[name].split())}" for name in names),
            "",
            ";".join(names),
            hashlib.sha256(request.content).hexdigest(),
        ]
        scope = f"{at[:8]}/{self.region}/{self.service}/aws4_request"
        digest = hashlib.sha256("\n".join(lines).encode()).hexdigest()
        key = f"AWS4{self.secret}".encode()
        for part in scope.split("/"):
            key = _hmac(key, part)
        signature = _hmac(key, f"{_ALGORITHM}\n{at}\n{scope}\n{digest}").hex()
        return (
            f"{_ALGORITHM} Credential={self.key_id}/{scope}, "
            f"SignedHeaders={';'.join(names)}, Signature={signature}"
        )


@dataclass(frozen=True)
class AwsSignIn:
    signature: Signature

    def secrets(self) -> tuple[str, ...]:
        return tuple(filter(None, (self.signature.secret, self.signature.session)))

    async def ready(self) -> httpx2.Auth:
        return self.signature

    async def renewed(self, _: httpx2.Auth, /) -> httpx2.Auth | None:
        return None

    def refusal(self, gateway: str) -> Refusal:
        look = "Check the access key id, its secret, the region and the clock of this computer"
        if self.signature.session:
            look = "Temporary keys last for hours at most: enter a new set, all three parts of it"
        return Refusal(
            unknown=f"{gateway} did not accept the AWS access key. {look}.",
            forbidden=f"The AWS access key for {gateway} is known, but its IAM policy or the "
            "model access of the account does not allow",
        )


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def _path(path: str) -> str:
    """Encoded once more than on the wire, as every service but S3 wants it."""
    return quote(path or "/", safe="/-_.~")


def _query(query: str) -> str:
    pairs = (part.partition("=") for part in query.split("&") if part)
    written = sorted(
        (quote(unquote(name), safe="-_.~"), quote(unquote(value), safe="-_.~"))
        for name, _, value in pairs
    )
    return "&".join(f"{name}={value}" for name, value in written)
