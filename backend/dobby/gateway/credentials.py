"""What signs in to each gateway: read from what people enter, sealed, and made ready again.

Every secret is sealed by itself, for its gateway and the hosts it may be sent to. It opens
nowhere else, and it is gone when the gateway is removed.
"""

import hashlib
import json
from collections.abc import Mapping
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from dobby.contract import GatewaySignIn, GatewaySignInWrite, GatewayWrite, SignInMethod
from dobby.core.clock import Clock
from dobby.core.crypto import SecretBox, SecretUnreadable
from dobby.core.errors import Invalid
from dobby.store.tables import GatewayRow

from .addresses import host_of
from .presets import preset_named
from .sign_in.aws import service_and_region
from .sign_in.base import KeySignIn, SignIn, Stored
from .sign_in.methods import METHODS, make_issuer, make_signature
from .sign_in.tokens import Report, Tokens, TokenSignIn

_MOST_HEADERS = 20
# Ordinary headers are shown to everyone who is signed in, and one of them says who is calling.
_LOOKS_SECRET = ("authorization", "cookie", "key", "token", "secret", "password")
_WARN_BEFORE = timedelta(days=30)
_RENEWS = (SignInMethod.GOOGLE, SignInMethod.ENTRA, SignInMethod.OAUTH)
_SHOWN = tuple(GatewaySignIn.model_fields)


class Credentials:
    def __init__(self, secrets: SecretBox, tokens: Tokens, clock: Clock) -> None:
        self._secrets = secrets
        self._tokens = tokens
        self._clock = clock

    def write(self, row: GatewayRow, write: GatewayWrite, base_url: str) -> None:
        """Take over what a person entered. The row still has its old address.

        Raises Invalid when a secret is missing, or would have to go to another host than the one
        it was entered for.
        """
        preset = preset_named(write.preset)
        moved = _server(row.base_url) != _server(base_url)
        method = self.check_method(row, write)
        if method in METHODS:
            self._write_parts(row, method, write.sign_in, base_url, moved=moved)
        else:
            self._write_key(row, write, method, base_url, moved=moved)
        if preset.needs_key and _method(row) == SignInMethod.NONE:
            raise Invalid(f"{preset.name} needs {_IN_WORDS[preset.sign_ins[0]]}.")
        self._write_headers(row, write, base_url, moved=moved)

    def check_method(self, row: GatewayRow, write: GatewayWrite) -> SignInMethod:
        """How the gateway will be signed in to. Raises Invalid when it does not take that."""
        preset = preset_named(write.preset)
        if write.sign_in:
            method = write.sign_in.method
        elif write.api_key is not None:
            method = SignInMethod.KEY if write.api_key.strip() else SignInMethod.NONE
        else:
            method = _method(row)
        if method not in (*preset.sign_ins, SignInMethod.NONE):
            ways = " or ".join(_IN_WORDS[way] for way in preset.sign_ins)
            raise Invalid(f"{preset.name} is signed in to with {ways}. {preset.warning}".strip())
        return method

    def is_same(self, row: GatewayRow, write: GatewayWrite) -> bool:
        """Whether the row already signs in in this way, so that nothing needs to change."""
        fresh = GatewayRow(
            name=row.name, preset=row.preset, base_url=row.base_url, created_at=row.created_at
        )
        fresh.id = row.id
        self.write(fresh, write, row.base_url)
        try:
            return self._content(fresh) == self._content(row)
        except SecretUnreadable:
            return False  # the master key was replaced, so seal it again

    def sign_in(self, row: GatewayRow, report: Report) -> SignIn:
        """Holds the secrets in the clear. Never store or log it."""
        method, preset = _method(row), preset_named(row.preset)
        if method not in METHODS:
            return KeySignIn(self._key(row), preset.key_header)
        secrets = self._parts(row)
        if method == SignInMethod.AWS:
            service = service_and_region(row.base_url)[0] or preset.aws_service
            return make_signature(row.sign_in, secrets, service, self._clock.now)
        issuer = make_issuer(method, row.sign_in, secrets, self._clock.now)
        written = json.dumps([row.sign_in, sorted(row.sealed_parts.items())], sort_keys=True)
        version = hashlib.sha256(written.encode()).hexdigest()
        return TokenSignIn(row.id, version, issuer, self._tokens, report)

    def forget(self, gateway_id: str) -> None:
        """What is sealed goes with its row. This is what is still in memory."""
        self._tokens.forget(gateway_id)

    def secret_headers(self, row: GatewayRow) -> dict[str, str]:
        place = _place(row, row.base_url)
        return {
            name: self._secrets.open(sealed, context=f"{place}:header:{name.lower()}")
            for name, sealed in row.secret_headers.items()
        }

    def public(self, row: GatewayRow) -> GatewaySignIn:
        method = _method(row)
        shown = {name: value for name, value in row.sign_in.items() if name in _SHOWN and value}
        renews = method in _RENEWS
        return GatewaySignIn.model_validate(
            shown
            | {
                "method": method,
                "uses_certificate": method == SignInMethod.ENTRA
                and "private_key" in row.sealed_parts,
                "warning": self._warning(row),
                "renews": renews,
                "renewed_at": row.renewed_at,
                "renewal_works": row.renewed_for is not None if row.renewed_at else None,
                "valid_minutes": None if row.renewed_for is None else row.renewed_for // 60,
                "detail": row.renewal_detail,
            }
        )

    def _write_key(
        self,
        row: GatewayRow,
        write: GatewayWrite,
        method: SignInMethod,
        base_url: str,
        *,
        moved: bool,
    ) -> None:
        key = "" if method == SignInMethod.NONE else write.api_key
        if key is None:
            if method != _method(row):
                raise Invalid("Enter the key.")
            if row.sealed_key and moved:
                raise Invalid(_AGAIN.format(what="key"))
            return
        key = key.strip()
        if not key.isascii() or not key.isprintable():
            raise Invalid("The key has characters that no key has. Copy it again.")
        self._forget(row)
        row.sign_in = {"method": (SignInMethod.KEY if key else SignInMethod.NONE).value}
        context = _place(row, base_url)
        row.sealed_key = self._secrets.seal(key, context=context) if key else None
        row.key_hint = key[-4:] if len(key) >= 12 else ""

    def _write_parts(
        self,
        row: GatewayRow,
        method: SignInMethod,
        entered: GatewaySignInWrite | None,
        base_url: str,
        *,
        moved: bool,
    ) -> None:
        if entered is None:
            if moved:
                raise Invalid(_AGAIN.format(what=_IN_WORDS[method]))
            return
        stored = METHODS[method].read(entered, base_url)
        kept = {}
        known = row.sign_in if _method(row) == method else {}
        if known and not moved and known.get("sent_to") == stored.sent_to:
            kept = dict(row.sealed_parts)
        else:
            known = {}
        sealed = self._sealed(row, stored, kept, base_url)
        if not any(part in sealed for part in METHODS[method].needs):
            again = " It has to be entered again when the address or its owner changes."
            raise Invalid(METHODS[method].missing + (again if row.sealed_parts else ""))
        if not known or known != known | stored.public or sealed != row.sealed_parts:
            self._forget(row)
        ends = entered.secret_ends_on
        row.sign_in = {
            **known,
            **stored.public,
            "method": method.value,
            "sent_to": stored.sent_to,
            "secret_ends_on": ends.isoformat() if ends else None,
        }
        row.sealed_parts = sealed

    def _sealed(
        self, row: GatewayRow, stored: Stored, kept: dict[str, str], base_url: str
    ) -> dict[str, str]:
        sealed = dict(kept)
        for part, secret in stored.secrets.items():
            if secret is None:
                continue
            sealed.pop(part, None)
            if secret := secret.strip():
                context = _part_context(row, base_url, stored.sent_to, part)
                sealed[part] = self._secrets.seal(secret, context=context)
        return sealed

    def _write_headers(
        self, row: GatewayRow, write: GatewayWrite, base_url: str, *, moved: bool
    ) -> None:
        _check_headers(write.headers, secret=False)
        row.headers = write.headers
        entered = write.secret_headers
        if entered is None:
            if row.secret_headers and moved:
                raise Invalid(_AGAIN.format(what="secret headers"))
            return
        _check_headers({name: value or "x" for name, value in entered.items()}, secret=True)
        sealed = {}
        for name, value in entered.items():
            if value is None:
                if moved or name not in row.secret_headers:
                    raise Invalid(f'Enter the value of the header "{name}".')
                sealed[name] = row.secret_headers[name]
            else:
                context = f"{_place(row, base_url)}:header:{name.lower()}"
                sealed[name] = self._secrets.seal(value.strip(), context=context)
        row.secret_headers = sealed

    def _forget(self, row: GatewayRow) -> None:
        """What was known of another way to sign in, and how it went."""
        row.sealed_key, row.key_hint, row.sealed_parts = None, "", {}
        row.renewed_at, row.renewed_for, row.renewal_detail = None, None, ""

    def _key(self, row: GatewayRow) -> str:
        if row.sealed_key is None:
            return ""
        return self._secrets.open(row.sealed_key, context=_place(row, row.base_url))

    def _parts(self, row: GatewayRow) -> dict[str, str]:
        sent_to = row.sign_in.get("sent_to", "")
        return {
            part: self._secrets.open(
                sealed, context=_part_context(row, row.base_url, sent_to, part)
            )
            for part, sealed in row.sealed_parts.items()
        }

    def _content(self, row: GatewayRow) -> tuple[Any, ...]:
        settings = {name: value for name, value in row.sign_in.items() if value}
        settings.pop("method", None)
        return (
            _method(row), self._key(row), self._parts(row), self.secret_headers(row), settings
        )  # fmt: skip

    def _warning(self, row: GatewayRow) -> str:
        stated = row.sign_in.get("secret_ends_on")
        if not stated:
            return ""
        today = self._clock.now().date()
        left = type(today).fromisoformat(stated) - today
        if left < timedelta(0):
            return f"The client secret ended on {stated}, as it was entered here. Enter a new one."
        if left > _WARN_BEFORE:
            return ""
        when = {0: "today", 1: "tomorrow"}.get(left.days, f"in {left.days} days")
        return f"The client secret ends {when}, on {stated}. Create a new one and enter it here."


_AGAIN = (
    "Enter the {what} again: the address now belongs to another server, and a secret is only sent "
    "to the one it was entered for."
)
_IN_WORDS = {
    SignInMethod.NONE: "nothing",
    SignInMethod.KEY: "an API key",
    SignInMethod.AWS: "an AWS access key",
    SignInMethod.GOOGLE: "a service account",
    SignInMethod.ENTRA: "Microsoft Entra ID",
    SignInMethod.OAUTH: "an OAuth client",
}


def _method(row: GatewayRow) -> SignInMethod:
    """Until something is entered, there is no key."""
    return SignInMethod(row.sign_in.get("method", SignInMethod.NONE))


def _place(row: GatewayRow, base_url: str) -> str:
    return f"gateway:{row.id}:{host_of(base_url)}"


def _server(base_url: str) -> tuple[str, str]:
    """Without encryption it counts as another one: anybody on the way could read the secret."""
    return urlsplit(base_url).scheme, host_of(base_url)


def _part_context(row: GatewayRow, base_url: str, sent_to: str, part: str) -> str:
    return f"{_place(row, base_url)}:{sent_to}:{part}"


def _check_headers(headers: Mapping[str, str], *, secret: bool) -> None:
    if len(headers) > _MOST_HEADERS:
        raise Invalid(f"A gateway can have at most {_MOST_HEADERS} headers.")
    for name, value in headers.items():
        if not name.isascii() or not name.replace("-", "").replace("_", "").isalnum():
            raise Invalid(f'"{name}" is not a name for a header.')
        if not value.strip() or not value.isascii() or not value.isprintable():
            raise Invalid(f'The header "{name}" has a value that cannot be sent.')
        if name.lower() == "user-agent":
            raise Invalid("Dobby always says that it is Dobby, so this header cannot be set.")
        if name.lower() == "authorization":
            raise Invalid("Put the credential in the key field and not in this header.")
        if not secret and any(word in name.lower() for word in _LOOKS_SECRET):
            raise Invalid(
                f'Enter "{name}" as a secret header, or its value in the key field: ordinary '
                "headers are visible to everyone who is signed in."
            )
