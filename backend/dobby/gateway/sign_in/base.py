"""What every way to sign in has in common, and the simplest ones: a key, or nothing."""

from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any, Protocol, override

import httpx2


@dataclass(frozen=True)
class Refusal:
    """What it means when a gateway turns a request away, and what to look at."""

    unknown: str  # it does not know who is calling (401)
    forbidden: str  # it knows, and says no (403)


class SignIn(Protocol):
    def secrets(self) -> tuple[str, ...]:
        """What must be taken out of everything a gateway says before anyone sees it."""
        ...

    async def ready(self) -> httpx2.Auth:
        """What to sign the next request with. Raises RequestFailed when there is nothing."""
        ...

    async def renewed(self, refused: httpx2.Auth, /) -> httpx2.Auth | None:
        """Something newer than what was refused, or None when asking again would not help."""
        ...

    def refusal(self, gateway: str) -> Refusal: ...


@dataclass(frozen=True)
class Stored:
    """What a person entered, taken apart: what may be shown, and what is sealed."""

    public: dict[str, Any]
    secrets: dict[str, str | None] = field(default_factory=dict)  # None keeps the one there is
    sent_to: str = ""  # where else than to the gateway itself the secrets go


class HeaderAuth(httpx2.Auth):
    """Puts a credential in one header, and takes out whatever stood in the usual one."""

    def __init__(self, name: str, value: str) -> None:
        self._name = name
        self._value = value

    @override
    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        request.headers.pop("Authorization", None)
        if self._value:
            request.headers[self._name] = self._value
        yield request

    @override
    def __repr__(self) -> str:
        return f"HeaderAuth({self._name!r})"


def bearer(token: str) -> HeaderAuth:
    return HeaderAuth("Authorization", f"Bearer {token}" if token else "")


@dataclass(frozen=True)
class KeySignIn:
    """A key that never changes by itself, or none."""

    key: str = field(default="", repr=False)
    header: str = ""  # empty sends it as a bearer token

    def secrets(self) -> tuple[str, ...]:
        return (self.key,) if self.key else ()

    async def ready(self) -> httpx2.Auth:
        return HeaderAuth(self.header, self.key) if self.header else bearer(self.key)

    async def renewed(self, _: httpx2.Auth, /) -> httpx2.Auth | None:
        return None

    def refusal(self, gateway: str) -> Refusal:
        again = "Enter it again" if self.key else "Enter one"
        return Refusal(
            unknown=f"{gateway} did not accept the key. {again}.",
            forbidden=f"The key for {gateway} may not use",
        )
