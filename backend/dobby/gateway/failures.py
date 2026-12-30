"""Reading a gateway's refusal: what it means, and what can be done about it.

Gateways agree on little here. The fields are used where they help and the words otherwise.
"""

import math
import re
from collections.abc import Mapping
from email.utils import parsedate_to_datetime

import httpx2
import openai

from .addresses import in_container, is_loopback, through_docker_host
from .errors import (
    ClientNotAllowed,
    ContentRefused,
    ContextOverflow,
    KeyRejected,
    ModelError,
    ModelInterrupted,
    ModelNotAllowed,
    ModelUnavailable,
    NoPrivateProvider,
    PaymentRequired,
)

_PASSING_STATUS = {408, 425, 429}
_PASSING = re.compile(
    r"overloaded|unavailable|rate_limit|timeout|timed.?out|server_error|internal_error"
)
_NO_CREDIT = re.compile(r"insufficient_quota|payment_required|insufficient.(credit|balance|funds)")
_WRONG_CLIENT = re.compile(r"unauthori[sz]ed.client|client.{0,20}not.(allowed|supported|approved)")
_TOO_LONG = re.compile(
    r"context_length_exceeded|context.(length|window|size)|too many (input )?tokens"
    r"|prompt is too long|input is too long|reduce the length|maximum.{0,20}tokens.{0,30}exceed"
)
# More at once than the account may ever send, so waiting would not help.
_TOO_LARGE = re.compile(
    r"request (is )?too large|request entity too large|reduce your message size"
)
_POLICY = re.compile(
    r"content_policy|content_filter|content.(management.)?policy|content.blocked|moderation"
    r"|flagged|safety.system"
)
_NO_PROVIDER = re.compile(
    r"no (endpoints|providers?|allowed providers).{0,60}(data.policy|privacy)"
)
_LONGEST_QUOTE = 300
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
        if _NO_CREDIT.search(self.text) or self.is_too_large:
            return False
        if self.status is None:
            return True  # no connection, a broken one, or no answer in time
        return (
            self.status in _PASSING_STATUS
            or self.status >= 500
            or (self.status < 400 and bool(_PASSING.search(self.kind)))
        )

    def hide(self, secret: str | None) -> None:
        """Some gateways repeat the key they refuse, and what they say is shown to everyone."""
        if secret:
            self.message = self.message.replace(secret, "[key]")


def from_sdk(error: openai.APIError, *, started: bool) -> RequestFailed:
    if isinstance(error, openai.APIStatusError):
        return from_response(error.response, error.body)
    if isinstance(error, openai.APIConnectionError):
        cause = error.__cause__
        reached = not isinstance(
            cause, (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
        )
        reason = f"{type(cause).__name__}: {cause}" if cause else error.message
        return RequestFailed(reason, unreachable=not reached, started=started)
    return from_body(error.body or error.message, started=started)


def from_response(response: httpx2.Response, body: object = None) -> RequestFailed:
    if not isinstance(body, dict):
        body = _body(response)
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


def not_an_answer(text: str) -> RequestFailed:
    if _WEB_PAGE.search(text[:500]):
        return RequestFailed("There is a web page at this address and not an API.", status=404)
    if not text.strip():
        return RequestFailed("The answer is empty.", status=502)
    return RequestFailed(f"The answer is not JSON: {_quote(text)}", status=502)


def explain(failure: RequestFailed, *, gateway: str, base_url: str, model: str = "") -> Exception:
    """The error to raise for a failure nobody could work around."""
    said = f'{gateway} says: "{_quote(failure.message)}"'
    text, status = failure.text, failure.status
    if status in (400, 401, 403) and _WRONG_CLIENT.search(text):
        return ClientNotAllowed(
            f"{gateway} admits only programs it has approved, and it refused Dobby. Your key may "
            f"be fine. Ask {gateway} to admit Dobby, or use another gateway. {said}"
        )
    if status == 402 or _NO_CREDIT.search(text):
        return PaymentRequired(f"The account at {gateway} has no credit left. Top it up. {said}")
    if failure.is_too_large or (_TOO_LONG.search(text) and status in (200, 400, 422, 500)):
        return ContextOverflow(f"The conversation is too long for {model}. {said}")
    if _NO_PROVIDER.search(text):
        return NoPrivateProvider(
            f"No provider of {model} accepts the privacy terms that apply here. Choose another "
            f"model, or ask an owner to change the terms. {said}"
        )
    if _POLICY.search(text):
        return ContentRefused(f"The provider's content policy rejected the request. {said}")
    if status == 401 or (status == 403 and not model):
        return KeyRejected(f"{gateway} did not accept the key. Enter it again. {said}")
    if status == 403:
        return ModelNotAllowed(f"The key for {gateway} may not use {model}. {said}")
    if failure.unreachable:
        return ModelUnavailable(_unreachable(failure, gateway, base_url))
    if failure.started:
        return ModelInterrupted(
            f"The answer from {model} broke off. {said}", partial=failure.partial
        )
    if failure.is_passing:
        wait = failure.retry_after
        return ModelUnavailable(f"{model or gateway} is not available. {said}", retry_after=wait)
    if status == 404 and not model:
        return ModelError(f"Nothing answers at {base_url}. Check the address. {said}")
    return ModelError(f"{model or gateway} cannot answer this request. {said}")


def _unreachable(failure: RequestFailed, gateway: str, base_url: str) -> str:
    message = f"Dobby cannot reach {gateway} at {base_url} ({failure.message})."
    if is_loopback(base_url) and in_container():
        return (
            f"{message} Dobby runs in a container, where this address means the container itself. "
            f"For a server on your computer, use {through_docker_host(base_url)}."
        )
    return f"{message} Check the address, and that the server is running and accepts connections."


def _read(error: object) -> tuple[str, str, str, int | None]:
    """The message, every code and type there is, the parameter, and a numeric code."""
    if not isinstance(error, dict):
        return _quote(str(error)) if error else "", "", "", None
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    code = error.get("code")
    names = [code, error.get("type"), metadata.get("error_type"), metadata.get("provider_code")]
    message = str(error.get("message") or error.get("detail") or "")
    raw = metadata.get("raw")  # OpenRouter puts what the provider really said here
    if isinstance(raw, str) and raw and raw not in message:
        message = f"{message}: {_quote(raw)}"
    kind = " ".join(str(name) for name in names if name)
    number = (
        int(code) if isinstance(code, int) or (isinstance(code, str) and code.isdigit()) else None
    )
    return message, kind, str(error.get("param") or ""), number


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
        else:
            seconds = float(stated)
    except KeyError, ValueError:
        return None
    return min(max(seconds, 0.0), _LONGEST_WAIT) if math.isfinite(seconds) else None


def _quote(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _LONGEST_QUOTE else f"{text[:_LONGEST_QUOTE]}…"
