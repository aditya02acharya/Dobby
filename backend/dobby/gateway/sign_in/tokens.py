"""Access tokens that end, and new ones in time.

One place for every server that gives tokens: Microsoft Entra ID, Google and any other OAuth 2.0
server. Tokens stay in the memory of this process. Nothing here writes one down.
"""

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, override

import httpx2

from dobby.core.addresses import AddressRefused, NameNotFound
from dobby.core.answers import CompressedAnswer, sent_compressed
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.gateway.errors import KeyRejected, ModelUnavailable
from dobby.gateway.failures import RequestFailed, without_secrets

from .base import HeaderAuth, Refusal

log = logging.getLogger(__name__)

_EARLY = 300.0  # seconds before the end at which a new token is fetched
_EARLY_SHARE = 0.2  # of the token's life, for short ones
_LEAST = 30.0  # seconds a token must still have to be sent with a request
_LEAST_SHARE = 0.05
_UNSAID = 300.0  # the life of a token whose server does not say how long it lasts
_LONGEST = 86_400.0
_TRY_AGAIN = 30.0  # seconds, while the old token is still good
_PATIENCE = 20.0  # seconds for one answer of the token server
_PASSING = {408, 425, 429}
_STATEMENTS = ("client_assertion", "assertion")
_UNKNOWN_CLIENT = ("invalid_client", "unauthorized_client", "access_denied")


@dataclass(frozen=True)
class Question:
    """How to ask for a token."""

    url: str
    form: dict[str, str] = field(repr=False)
    basic: tuple[str, str] | None = field(default=None, repr=False)  # id and secret in a header

    def secrets(self) -> tuple[str, ...]:
        """A signed statement is as good as a secret while it lasts."""
        return tuple(self.form[name] for name in _STATEMENTS if name in self.form)


class Issuer(Protocol):
    @property
    def name(self) -> str:
        """Who gives the tokens, for people: "Microsoft Entra ID"."""
        ...

    def secrets(self) -> tuple[str, ...]: ...

    def questions(self) -> list[Question]:
        """The ways to ask, to be tried in turn while the server does not know the client.

        Made anew each time, because a signed statement is good for minutes only.
        """
        ...

    def explain(self, answer: Mapping[str, Any]) -> str:
        """Why it refused, and which field to look at."""
        ...

    def refusal(self, gateway: str) -> Refusal:
        """What it means when a gateway refuses a token that is good."""
        ...


@dataclass(frozen=True)
class Renewal:
    """The outcome of asking for a token once."""

    seconds: int | None  # how long the token lasts; None: there is none
    problem: str = ""


type Report = Callable[[Renewal], Awaitable[None]]


class SignInFailed(RequestFailed):
    """There is no token, so nothing was sent to the gateway."""

    def __init__(self, problem: str, *, passing: bool, retry_after: float | None = None) -> None:
        status = None if passing else 401
        super().__init__(problem, status=status, unreachable=passing, retry_after=retry_after)

    @override
    def as_error(self) -> DobbyError:
        if self.unreachable:
            return ModelUnavailable(self.message, retry_after=self.retry_after)
        return KeyRejected(self.message)


class _UnknownClient(SignInFailed):
    pass


@dataclass
class _Held:
    token: str = field(default="", repr=False)
    good_until: float = 0.0  # by the clock that never goes back, so a wrong date does no harm
    renew_at: float = 0.0
    least: float = 0.0
    way: int = 0  # which of the issuer's questions the server understood the last time
    flight: asyncio.Task[None] | None = None


class Tokens:
    """The tokens of this process, one for each credential."""

    def __init__(self, http: httpx2.AsyncClient, clock: Clock) -> None:
        self.http = http
        self._clock = clock
        self._held: dict[str, tuple[str, _Held]] = {}

    async def get(
        self, owner: str, version: str, issuer: Issuer, report: Report, *, but_not: str = ""
    ) -> str:
        """A token with enough life left, other than `but_not`.

        `owner` has one credential at a time and `version` says which, so a changed secret never
        lives on in an old token. However many ask at once, the server is asked once.
        """
        held = self._of(owner, version)
        now = self._clock.monotonic()
        usable = held.token != but_not and now < held.good_until - held.least
        if usable and now < held.renew_at:
            return held.token
        flight = held.flight
        if flight is None:
            flight = held.flight = asyncio.create_task(self._renew(held, issuer, report))
            flight.add_done_callback(_settled)
        if usable:
            return held.token  # it is good for this request; the next one gets the new one
        try:
            # Shielded: one caller that is cancelled must not take the token from the others.
            await asyncio.shield(flight)
        except SignInFailed:
            if held.token in ("", but_not) or self._clock.monotonic() >= held.good_until:
                raise
        return held.token

    def forget(self, owner: str) -> None:
        self._held.pop(owner, None)

    async def close(self) -> None:
        flights = [held.flight for _, held in self._held.values() if held.flight]
        for flight in flights:
            flight.cancel()
        await asyncio.gather(*flights, return_exceptions=True)
        await self.http.aclose()

    def _of(self, owner: str, version: str) -> _Held:
        known = self._held.get(owner)
        if known is None or known[0] != version:
            known = self._held[owner] = (version, _Held())
        return known[1]

    async def _renew(self, held: _Held, issuer: Issuer, report: Report) -> None:
        try:
            token, seconds = await self._ask_in_turn(held, issuer)
        except SignInFailed as failure:
            held.renew_at = self._clock.monotonic() + _TRY_AGAIN
            await _tell(report, Renewal(None, failure.message))
            raise
        else:
            early = min(_EARLY, seconds * _EARLY_SHARE)
            # Spread out, so that two processes or gateways do not always ask together.
            early *= random.uniform(0.8, 1.2)  # noqa: S311
            now = self._clock.monotonic()
            held.token, held.good_until = token, now + seconds
            held.renew_at, held.least = (
                now + seconds - early,
                min(_LEAST, seconds * _LEAST_SHARE),
            )
            await _tell(report, Renewal(int(seconds)))
        finally:
            held.flight = None

    async def _ask_in_turn(self, held: _Held, issuer: Issuer) -> tuple[str, float]:
        questions = issuer.questions()
        *others, last = sorted(range(len(questions)), key=lambda way: way != held.way)
        for way in others:
            try:
                answer = await self._ask(issuer, questions[way])
            except _UnknownClient:
                continue
            held.way = way
            return answer
        answer = await self._ask(issuer, questions[last])
        held.way = last
        return answer

    async def _ask(self, issuer: Issuer, question: Question) -> tuple[str, float]:
        """The token and how many seconds it lasts, counted from now."""
        try:
            response = await self.http.post(
                question.url,
                data=question.form,
                auth=httpx2.BasicAuth(*question.basic)
                if question.basic
                else httpx2.USE_CLIENT_DEFAULT,
                headers={"Accept": "application/json"},
                timeout=_PATIENCE,
                follow_redirects=False,  # the secret goes to this address only
            )
            answer = _read(response)
        except AddressRefused as error:
            raise SignInFailed(
                f"{issuer.name} was not asked for a token: {error}", passing=False
            ) from error
        except CompressedAnswer as error:
            passing = error.status in _PASSING or error.status >= 500
            raise SignInFailed(sent_compressed(issuer.name), passing=passing) from error
        except (httpx2.TransportError, NameNotFound, OSError) as error:
            raise SignInFailed(
                f"{issuer.name} cannot be reached for a new token ({type(error).__name__}).",
                passing=True,
            ) from error
        status = response.status_code
        token = answer.get("access_token")
        if status == 200 and isinstance(token, str) and token.isascii() and token.isprintable():
            return token, _life(answer.get("expires_in"))
        busy = answer.get("error") in ("temporarily_unavailable", "server_error", "slow_down")
        if status in _PASSING or status >= 500 or busy:
            raise SignInFailed(
                f"{issuer.name} gives no tokens at the moment (HTTP {status}).",
                passing=True,
                retry_after=_seconds(response.headers.get("retry-after")),
            )
        if "error" not in answer:
            raise SignInFailed(
                f"{issuer.name} answered without a token (HTTP {status}). Check the address of "
                "its token endpoint.",
                passing=False,
            )
        secrets = (*issuer.secrets(), *question.secrets())
        said = {
            name: without_secrets(value, *secrets) if isinstance(value, str) else value
            for name, value in answer.items()
        }  # before an issuer shortens it, because half a secret would not be found
        kind = _UnknownClient if answer["error"] in _UNKNOWN_CLIENT else SignInFailed
        raise kind(issuer.explain(said), passing=False)


@dataclass(frozen=True)
class TokenSignIn:
    owner: str  # the gateway's id
    version: str  # changes with anything that was entered
    issuer: Issuer
    tokens: Tokens = field(repr=False)
    report: Report = field(repr=False)
    _given: list[str] = field(default_factory=list, init=False, repr=False)

    def secrets(self) -> tuple[str, ...]:
        """With every token that was sent, because another call may have renewed it meanwhile."""
        return (*self.issuer.secrets(), *self._given)

    async def ready(self) -> httpx2.Auth:
        return _TokenAuth(await self._get())

    async def renewed(self, refused: httpx2.Auth, /) -> httpx2.Auth | None:
        """It may have been withdrawn before its time, so one new token is worth a try."""
        if not isinstance(refused, _TokenAuth):
            return None
        return _TokenAuth(await self._get(but_not=refused.token))

    def refusal(self, gateway: str) -> Refusal:
        return self.issuer.refusal(gateway)

    async def _get(self, but_not: str = "") -> str:
        token = await self.tokens.get(
            self.owner, self.version, self.issuer, self.report, but_not=but_not
        )
        if token not in self._given:
            self._given.append(token)
        return token


class _TokenAuth(HeaderAuth):
    def __init__(self, token: str) -> None:
        super().__init__("Authorization", f"Bearer {token}")
        self.token = token


def _settled(flight: asyncio.Task[None]) -> None:
    """A renewal that nobody waited for has reported its failure already."""
    if not flight.cancelled():
        flight.exception()


async def _tell(report: Report, renewal: Renewal) -> None:
    try:
        await report(renewal)
    except Exception as error:  # noqa: BLE001 - a token is worth more than the note about it
        log.warning("The renewal of a token could not be noted: %s", type(error).__name__)


def _read(response: httpx2.Response) -> dict[str, Any]:
    try:
        answer = response.json()
    except ValueError:
        return {}
    return answer if isinstance(answer, dict) else {}


def _life(stated: object) -> float:
    seconds = _seconds(stated)
    return _UNSAID if not seconds else min(seconds, _LONGEST)


def _seconds(stated: object) -> float | None:
    """Some servers write the number as text."""
    if isinstance(stated, bool) or not isinstance(stated, (int, float, str)):
        return None
    try:
        seconds = float(stated)
    except ValueError:
        return None
    return seconds if 0 < seconds < float("inf") else None
