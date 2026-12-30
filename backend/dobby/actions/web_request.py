"""The action of sending a request to a web address, such as another system's API or webhook."""

import asyncio
import json
import re
from collections.abc import Callable
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field

from dobby.contract import Verb
from dobby.core.canonical import fingerprint
from dobby.core.characters import show_hidden
from dobby.core.config import Settings
from dobby.core.crypto import SecretBox, SecretUnreadable
from dobby.core.errors import Invalid
from dobby.sources.addresses import (
    AddressRefused,
    NameNotFound,
    Target,
    check_name,
    check_port,
    read_target,
)
from dobby.sources.setup import build_transport

from .addresses import remarks
from .executors import (
    CANNOT_TELL,
    EffectFailed,
    EffectUnknown,
    Finding,
    Order,
    Prepared,
    Verification,
)
from .requests import read_request

_HEADER_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}")
_SECRET_NAME = re.compile(r"auth|token|key|secret|cookie|signature|passw|credential", re.IGNORECASE)
_OURS = frozenset(  # set by us or by the connection; another value could smuggle a second request
    {
        "host",
        "connection",
        "content-length",
        "transfer-encoding",
        "te",
        "trailer",
        "upgrade",
        "expect",
        "proxy-authorization",
        "proxy-connection",
        "idempotency-key",
        "user-agent",
    }
)
_LARGEST_BODY = 500_000  # bytes
_TIMEOUT = httpx2.Timeout(60.0, connect=15.0)
_READING_SECONDS = 20
_LARGEST_ANSWER = 64_000  # bytes
_LARGEST_PAGE = 1_500_000
_LONGEST_ANSWER_SHOWN = 600
# These do not say whether it was carried out. Many forms answer with 303 when it was.
_AMBIGUOUS = frozenset({301, 302, 303, 408})

type Transport = Callable[[], httpx2.AsyncBaseTransport]


def build_public_transport(settings: Settings) -> httpx2.AsyncBaseTransport:
    """Jobs may read hosts in DOBBY_ALLOWED_PRIVATE_HOSTS, but not write to them."""
    return build_transport(settings, private_hosts=False)


class WebRequest(BaseModel):
    """What the agent may choose."""

    model_config = ConfigDict(extra="forbid")

    method: Literal["POST", "PUT", "PATCH", "DELETE"]
    url: str = Field(max_length=4_000, description="The full public address.")
    headers: dict[str, str] = Field(default={}, max_length=30)
    body: str | dict[str, Any] | list[Any] | None = Field(
        default=None, description="Text, or an object that is sent as JSON."
    )
    verb: Verb | None = Field(
        default=None, description='Say "publish" or "spend" if that is what it does.'
    )
    check_url: str = Field(
        default="",
        max_length=4_000,
        description="An address on the same host that shows whether it happened.",
    )
    check_text: str = Field(
        default="", max_length=500, description="Text that appears there once it happened."
    )


class WebRequestExecutor:
    """`transport` keeps every request out of private networks: see `build_public_transport`."""

    tool = "web_request"

    def __init__(self, transport: Transport, secrets: SecretBox, settings: Settings) -> None:
        self._transport = transport
        self._secrets = secrets
        self._own_domains = settings.own_domains

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:  # noqa: ARG002
        wanted = read_request(WebRequest, request)
        url, target = _read_url(wanted.url)
        body, media_type = _body(wanted.body)
        names = {name.lower() for name in wanted.headers}
        headers: dict[str, str] = {}
        secrets: dict[str, str] = {}
        if body and "content-type" not in names:
            headers["Content-Type"] = media_type
        for name, value in wanted.headers.items():
            _check_header(name, value)
            headers[name] = value
            if _SECRET_NAME.search(name):
                headers[name] = (
                    f"(hidden, ends in {value[-4:]})" if len(value) >= 16 else "(hidden)"
                )
                secrets[name] = self._secrets.seal(value, context=_context(target))
        check_url = ""
        if wanted.check_url or wanted.check_text:
            check_url, check_target = _read_url(wanted.check_url)
            if check_target != target:
                raise Invalid("`check_url` must be on the same host as `url`.")
            if not wanted.check_text:
                raise Invalid("Say in `check_text` what appears at `check_url` once it happened.")
        payload = {
            "method": wanted.method,
            "url": url,
            "headers": headers,
            "body": body,
            "check_url": check_url,
            "check_text": wanted.check_text,
        }
        notes = remarks([target.host], self._own_domains)
        if target.scheme == "http":
            notes.append("not encrypted on the way")
        return Prepared(
            payload=payload,
            verb=_verb(wanted),
            title=f"{wanted.method} request to {target.host}",
            destination=url,
            destination_note="; ".join(notes),
            preview=_preview(payload),
            definition=_DEFINITION,
            secrets=secrets,
        )

    async def objection(self, order: Order) -> str | None:
        if order.definition != _DEFINITION:
            return "Dobby has changed how it sends requests. Propose it again."
        return None

    async def execute(self, order: Order) -> str:
        payload = order.payload
        try:
            headers = self._open_headers(order)
        except SecretUnreadable as error:
            raise EffectFailed(f"Nothing was sent. {error.message}") from error
        async with self._client() as client:
            if payload["check_url"] and await _shows(client, payload, headers):
                raise EffectFailed(
                    f"Nothing was sent, because {payload['check_url']} already shows "
                    f"“{payload['check_text']}”."
                )
            receipt = await _send(client, payload, headers, key=order.action_id)
            if payload["check_url"]:
                seen = await _shows(client, payload, headers)
                receipt += (
                    f" Confirmed: {payload['check_url']} shows “{payload['check_text']}”."
                    if seen
                    else f" {payload['check_url']} does not show the expected text yet."
                )
        return receipt

    async def verify(self, order: Order) -> Verification:
        payload = order.payload
        if not payload["check_url"]:
            return CANNOT_TELL
        async with self._client() as client:
            seen = await _shows(client, payload, self._open_headers(order))
        if seen:
            detail = f"It happened: {payload['check_url']} shows “{payload['check_text']}”."
            return Verification(Finding.HAPPENED, detail)
        # It may still be under way there, so this is no proof that it did not happen.
        detail = f"{payload['check_url']} does not show the expected text."
        return Verification(Finding.CANNOT_TELL, detail)

    def _client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(
            transport=self._transport(),
            timeout=_TIMEOUT,
            follow_redirects=False,  # the approval covers this address and no other
            trust_env=False,
            headers={"User-Agent": "Dobby", "Accept": "*/*"},
        )

    def _open_headers(self, order: Order) -> dict[str, str]:
        context = _context(read_target(order.payload["url"]))
        opened = {
            name: self._secrets.open(sealed, context=context)
            for name, sealed in order.secrets.items()
        }
        return order.payload["headers"] | opened


_DEFINITION = fingerprint({"tool": WebRequestExecutor.tool, "revision": 1})


def _context(target: Target) -> str:
    return f"action:{target.scheme}://{target.host}:{target.port}"


def _read_url(written: str) -> tuple[str, Target]:
    """The address in one spelling, so that what is shown is what is contacted. Where its name
    leads is checked by the transport at the moment of connecting."""
    try:
        target = read_target(written)
        check_port(target)
        check_name(target)
    except AddressRefused as error:
        raise Invalid(str(error)) from error
    return str(httpx2.URL(written).copy_with(host=target.host, fragment=None)), target


def _verb(wanted: WebRequest) -> Verb:
    """The agent may say that a request takes more authority than usual, never less."""
    usual = Verb.SHARE if wanted.method == "POST" else Verb.CHANGE
    return wanted.verb if wanted.verb in {Verb.PUBLISH, Verb.SPEND} else usual


def _body(body: str | dict[str, Any] | list[Any] | None) -> tuple[str, str]:
    """The text that is sent. JSON is laid out for the person who reads it, and sent like that."""
    if body is None:
        return "", ""
    if isinstance(body, str):
        text, media_type = body, "text/plain; charset=utf-8"
    else:
        text, media_type = json.dumps(body, indent=2, ensure_ascii=False), "application/json"
    if len(text.encode("utf-8", "replace")) > _LARGEST_BODY:
        raise Invalid(f"The content is larger than {_LARGEST_BODY // 1000} kB. Send less.")
    return text, media_type


def _check_header(name: str, value: str) -> None:
    is_plain = value.isascii() and value.isprintable() and value == value.strip()
    if not _HEADER_NAME.fullmatch(name) or not is_plain:
        raise Invalid(f"The header {show_hidden(name)[:100]!r} has characters that headers cannot.")
    if name.lower() in _OURS:
        raise Invalid(f"The header {name} is set by Dobby. Leave it out.")


def _preview(payload: dict[str, Any]) -> str:
    lines = [f"{payload['method']} {payload['url']}"]
    lines += [f"{name}: {value}" for name, value in payload["headers"].items()]
    if payload["body"]:
        lines += ["", show_hidden(payload["body"])]
    if payload["check_url"]:
        lines += [
            "",
            f"Afterwards Dobby looks for “{show_hidden(payload['check_text'])}” at "
            f"{payload['check_url']}.",
        ]
    return "\n".join(lines)


async def _send(
    client: httpx2.AsyncClient, payload: dict[str, Any], headers: dict[str, str], *, key: str
) -> str:
    host = read_target(payload["url"]).host
    try:
        async with client.stream(
            payload["method"],
            payload["url"],
            headers={**headers, "Idempotency-Key": key},
            content=payload["body"].encode("utf-8", "replace"),
        ) as response:
            answer = await _beginning(response, _LARGEST_ANSWER)
    except (AddressRefused, NameNotFound) as error:
        reason = str(error) if isinstance(error, AddressRefused) else f"{host} was not found."
        raise EffectFailed(f"Nothing was sent. {reason}") from error
    except (
        httpx2.ConnectError,
        httpx2.ConnectTimeout,
        httpx2.PoolTimeout,
        httpx2.ProxyError,
    ) as error:
        raise EffectFailed(f"{host} could not be reached, so nothing was sent.") from error
    except httpx2.HTTPError as error:
        raise EffectUnknown(
            f"The connection to {host} broke before it answered, so the request may have had its "
            "effect."
        ) from error
    said = f"{host} answered HTTP {response.status_code}"
    if where := response.headers.get("location"):
        said += f", pointing to {where[:500]}"
    said += f": {answer.strip()[:_LONGEST_ANSWER_SHOWN]}" if answer.strip() else "."
    if response.is_success:
        return said
    if response.status_code in _AMBIGUOUS or response.status_code >= 500:
        raise EffectUnknown(f"{said} This does not say whether it was carried out.")
    raise EffectFailed(said)


async def _beginning(response: httpx2.Response, most: int) -> str:
    """What arrives of an answer within reason. It may be endless, or break off, and the status
    has already said what matters."""
    data = b""
    try:
        async with asyncio.timeout(_READING_SECONDS):
            async for chunk in response.aiter_bytes():
                data += chunk
                if len(data) >= most:
                    break
    except httpx2.HTTPError, TimeoutError:
        pass
    return data[:most].decode("utf-8", "replace")


async def _shows(
    client: httpx2.AsyncClient, payload: dict[str, Any], headers: dict[str, str]
) -> bool:
    """Whether the text a person can see is on the page they named. Failing to look is no."""
    try:
        async with client.stream("GET", payload["check_url"], headers=headers) as response:
            shown = await _beginning(response, _LARGEST_PAGE)
    except httpx2.HTTPError, AddressRefused, NameNotFound:
        return False
    return response.is_success and payload["check_text"] in shown
