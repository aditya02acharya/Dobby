"""Reading a gateway's refusal: what it means, and what can be done about it.

Gateways agree on little here. The fields are used where they help and the words otherwise.
"""

import math
import re
from collections.abc import Mapping
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import override

import httpx2
import openai

from dobby.core.addresses import AddressRefused, NameNotFound
from dobby.core.answers import CompressedAnswer, sent_compressed
from dobby.core.errors import DobbyError

from .errors import GatewayAddressRefused, ModelError

_PASSING_STATUS = {408, 425, 429}
_PASSING = re.compile(
    r"overloaded|unavailable|rate_limit|timeout|timed.?out|server_error|internal_error"
)
NO_CREDIT = re.compile(
    r"insufficient_quota|payment_required|insufficient.(credit|balance|funds)"
    r"|credit balance is too low|billing_error"
)
# More at once than the account may ever send, so waiting would not help.
_TOO_LARGE = re.compile(
    r"request (is )?too large|request entity too large|reduce your message size"
)
_LONGEST_QUOTE = 300
_CUT = "…"
LEAST_SECRET = 6  # characters; taking out anything shorter would tear words apart
_LONGEST_WAIT = 86_400.0


_WEB_PAGE = re.compile(r"<\s*(!doctype|html)", re.IGNORECASE)


class RequestFailed(Exception):
    """A request without a usable answer, in the gateway's own words."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        kind: str = "",
        param: str = "",
        retry_after: float | None = None,
        unreachable: bool = False,
        started: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.kind = kind.lower()  # its error codes and types, in one string
        self.param = param
        self.retry_after = retry_after
        self.unreachable = unreachable  # no connection, so no model has seen the request
        self.started = started  # a part of the answer had arrived
        self.partial = ""

    @property
    def text(self) -> str:
        return f"{self.kind} {self.message}".lower()

    @property
    def cost_nothing(self) -> bool:
        """Refused before a model did any work. A silent failure may have been paid for."""
        return self.unreachable or (self.status is not None and not self.started)

    @property
    def is_too_large(self) -> bool:
        return self.status == 413 or bool(_TOO_LARGE.search(self.text))

    @property
    def is_passing(self) -> bool:
        """The same request may work a little later."""
        if NO_CREDIT.search(self.text) or self.is_too_large:
            return False
        if self.status is None:
            return True  # no connection, a broken one, or no answer in time
        return (
            self.status in _PASSING_STATUS
            or self.status >= 500
            or (self.status < 400 and bool(_PASSING.search(self.kind)))
        )

    @override
    def __str__(self) -> str:
        return self.message  # as `hide` left it, because the log shows what an error came from

    def hide(self, *secrets: str) -> None:
        """Some gateways repeat the key they refuse, and what they say is shown to everyone."""
        self.message = without_secrets(self.message, *secrets)

    def as_error(self) -> DobbyError | None:
        """What to raise, when the failure knows that itself."""
        return None


class NotSent(RequestFailed):
    """The address may not be contacted. Trying again would not change that."""

    def __init__(self, why: str) -> None:
        super().__init__(f"Nothing was sent. {why} Check the gateway's address.", status=403)

    @override
    def as_error(self) -> DobbyError:
        return GatewayAddressRefused(self.message)


class Compressed(RequestFailed):
    """An answer that nobody unpacks. The next one would be no different, and may cost as much."""

    def __init__(self) -> None:
        super().__init__(sent_compressed("The gateway"))

    @property
    @override
    def is_passing(self) -> bool:
        return False

    @override
    def as_error(self) -> DobbyError:
        return ModelError(self.message)


def compressed(error: CompressedAnswer) -> RequestFailed:
    """Of a refusal, the status says whether to come back, and nobody can read why."""
    if error.status < 400:
        return Compressed()
    return RequestFailed(
        f"HTTP {error.status}. {sent_compressed('The gateway')}",
        status=error.status,
        retry_after=_retry_after(error.headers),
    )


def not_contacted(error: AddressRefused | NameNotFound) -> RequestFailed:
    if isinstance(error, AddressRefused):
        return NotSent(str(error))
    return RequestFailed(f"no address is known for {error}", unreachable=True)


def from_sdk(error: openai.APIError, *, started: bool) -> RequestFailed:
    if isinstance(error, openai.APIStatusError):
        if error.response.is_redirect:
            return redirected(error.response)
        return from_response(error.response, error.body)
    if isinstance(error, openai.APIConnectionError):
        cause = error.__cause__
        if isinstance(cause, CompressedAnswer):
            return compressed(cause)
        reached = not isinstance(
            cause, (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
        )
        reason = f"{type(cause).__name__}: {cause}" if cause else error.message
        return RequestFailed(reason, unreachable=not reached, started=started)
    return from_body(error.body or error.message, started=started)


def from_response(response: httpx2.Response, body: object = None) -> RequestFailed:
    if not isinstance(body, dict):
        body = _body(response)
    if isinstance(body, list) and body:
        body = body[0]  # Google puts its error into a list
    if isinstance(body, dict) and "error" in body:
        body = body["error"]
    message, kind, param, _ = _read(body)
    return RequestFailed(
        message or f"HTTP {response.status_code}",
        status=response.status_code,
        kind=kind,
        param=param,
        retry_after=_retry_after(response.headers),
    )


def from_body(error: object, *, started: bool) -> RequestFailed:
    """An error that came inside an answer, under a status that promised success."""
    message, kind, param, code = _read(error)
    status = code if code is not None and 400 <= code < 600 else 200
    return RequestFailed(
        message or "The gateway reported an error without saying what is wrong.",
        status=status,
        kind=kind,
        param=param,
        started=started,
    )


def redirected(response: httpx2.Response) -> RequestFailed:
    target = response.headers.get("location", "another address")
    return RequestFailed(
        f"This address sends on to {quote(target)}. Dobby does not follow, because a key goes "
        "only to the address it was entered for. Enter the new one if it is right.",
        status=404,
    )


def not_an_answer(text: str) -> RequestFailed:
    if _WEB_PAGE.search(text[:500]):
        return RequestFailed("There is a web page at this address and not an API.", status=404)
    if not text.strip():
        return RequestFailed("The answer is empty.", status=502)
    return RequestFailed(f"The answer is not JSON: {quote(text)}", status=502)


def _read(error: object) -> tuple[str, str, str, int | None]:
    """The message, every code and type there is, the parameter, and a numeric code."""
    if not isinstance(error, dict):
        return quote(str(error)) if error else "", "", "", None
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    code = error.get("code")
    names = [code, error.get("type"), metadata.get("error_type"), metadata.get("provider_code")]
    names += [error.get("status")]  # Google
    message = str(error.get("message") or error.get("detail") or "")
    raw = metadata.get("raw")  # OpenRouter puts what the provider really said here
    if isinstance(raw, str) and raw and raw not in message:
        message = f"{message}: {quote(raw)}"
    if filtered := _filtered(error.get("innererror")):
        message = f"{message} Found: {filtered}."
    kind = " ".join(str(name) for name in names if name)
    number = (
        int(code) if isinstance(code, int) or (isinstance(code, str) and code.isdigit()) else None
    )
    return message, kind, str(error.get("param") or ""), number


def _filtered(inner: object) -> str:
    """What the content filter of Azure objected to."""
    found = inner.get("content_filter_result") if isinstance(inner, dict) else None
    if not isinstance(found, dict):
        return ""
    return ", ".join(
        f"{str(name).replace('_', ' ')} ({about.get('severity') or 'detected'})"
        for name, about in found.items()
        if isinstance(about, dict) and about.get("filtered") is True
    )


def _body(response: httpx2.Response) -> object:
    try:
        return response.json()
    except ValueError:
        text = response.text
    return None if _WEB_PAGE.search(text[:500]) else text  # from a proxy; its status says enough


def _retry_after(headers: Mapping[str, str]) -> float | None:
    """Seconds, or a moment to compare with the gateway's own clock."""
    stated = headers.get("retry-after", "")
    try:
        if milliseconds := headers.get("retry-after-ms"):
            seconds = float(milliseconds) / 1000
        elif stated.endswith("GMT"):
            wait = parsedate_to_datetime(stated) - parsedate_to_datetime(headers["date"])
            seconds = wait.total_seconds()
        elif not stated and (reset := _exhausted_until(headers)):
            wait = datetime.fromisoformat(reset) - parsedate_to_datetime(headers["date"])
            seconds = wait.total_seconds()
        else:
            seconds = float(stated)
    except KeyError, ValueError, TypeError:
        return None
    return min(max(seconds, 0.0), _LONGEST_WAIT) if math.isfinite(seconds) else None


def _exhausted_until(headers: Mapping[str, str]) -> str:
    """When the limit that is used up starts anew, for Anthropic, which has several."""
    ending = "-remaining"
    resets = (
        headers.get(f"{name.removesuffix(ending)}-reset", "")
        for name, left in headers.items()
        if name.lower().startswith("anthropic-ratelimit-") and name.endswith(ending) and left == "0"
    )
    return max(resets, default="")


def quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _LONGEST_QUOTE else f"{text[:_LONGEST_QUOTE]}{_CUT}"


def without_secrets(text: str, *secrets: str) -> str:
    """Also without the beginning of a secret, where `quote` cut through it."""
    for secret in sorted(secrets, key=len, reverse=True):  # one may contain another
        if len(secret) < LEAST_SECRET:
            continue
        text = text.replace(secret, "[key]")
        pieces = text.split(_CUT)
        text = _CUT.join([*(_without_start(each, secret) for each in pieces[:-1]), pieces[-1]])
    return text


def _without_start(text: str, secret: str) -> str:
    """`text` without the part of `secret` that it ends with."""
    for length in range(min(len(secret), len(text)), LEAST_SECRET - 1, -1):
        if text.endswith(secret[:length]):
            return f"{text[:-length]}[key]"
    return text
