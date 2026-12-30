"""Taking a response apart, with a limit on everything the other side controls."""

import re
import zlib
from datetime import UTC, datetime
from email.message import Message
from email.utils import parsedate_to_datetime

import httpx2

from .fetched import FetchOutcome, FetchStopped

MEGABYTE = 1024 * 1024
ACCEPT_ENCODING = "gzip"  # the only one we unpack; others cannot be stopped half way

_READABLE = re.compile(
    r"(text|image)/.+"
    r"|application/(.+\+)?(json|xml)"
    r"|application/(x-)?(ndjson|yaml|toml|csv|sql|javascript)"
    r"|application/(pdf|x-pdf|msword|vnd\.(ms-|openxmlformats-|oasis\.).+)"
    # What these are will show when they are read. Some sites send every download like this.
    r"|(application|binary)/(octet-stream|(x-|force-)?download|zip|x-zip-compressed)|"
)
_TYPE_NAME = re.compile(r"[\w.+-]{1,60}(/[\w.+-]{1,80})?")
_LONGEST_WAIT = 7 * 24 * 3600  # seconds
_UNAVAILABLE_TO_US = {
    401: "it wants a sign-in",
    402: "it wants payment",
    403: "it may want a sign-in, or turn away automated readers",
    451: "it is not allowed to show this here",
}


def check_status(response: httpx2.Response, now: datetime) -> None:
    status = response.status_code
    host = response.request.url.host
    if response.is_success:
        return
    if status in {404, 410}:
        outcome, message = FetchOutcome.NOT_FOUND, f"{host} has no page at this address."
    elif status in _UNAVAILABLE_TO_US:
        outcome = FetchOutcome.DENIED
        message = (
            f"{host} refused access ({status}): {_UNAVAILABLE_TO_US[status]}. "
            "A person can save the page and add it as a file."
        )
    elif status == 429:
        outcome, message = FetchOutcome.RATE_LIMITED, f"{host} is getting too many requests."
    else:
        outcome = FetchOutcome.UNREACHABLE
        message = f"{host} answered with an error ({status})."
    wait = _seconds_until(response.headers.get("Retry-After", ""), now)
    if wait:
        message += f" It asks to wait {wait:.0f} seconds."
    raise FetchStopped(outcome, message, status_code=status, retry_after=wait)


def content_type(response: httpx2.Response) -> tuple[str, str]:
    """Media type and character set. Refuses what cannot hold text."""
    header = response.headers.get("Content-Type", "")
    message = Message()
    message["Content-Type"] = header
    media_type = header.partition(";")[0].strip().lower()
    if not _READABLE.fullmatch(media_type):
        raise FetchStopped(
            FetchOutcome.UNSUPPORTED,
            f"This is {_named(media_type)}, which has no text to read.",
            status_code=response.status_code,
        )
    charset = message.get_param("charset", "")
    return media_type, charset if isinstance(charset, str) else ""


async def read_body(response: httpx2.Response, limit: int) -> bytes:
    """The body with its compression undone, never holding more than `limit` bytes."""
    declared = response.headers.get("Content-Length", "")
    if declared.isdecimal() and int(declared) > limit:
        raise _too_large(limit)
    match response.headers.get("Content-Encoding", "").strip().lower():
        case "" | "identity":
            unpack = None
        case "gzip" | "x-gzip":
            unpack = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
        case _:
            raise FetchStopped(
                FetchOutcome.UNSUPPORTED, "The site used a compression that we do not read."
            )
    received = bytearray()
    try:
        async for chunk in response.aiter_raw():
            # Stops unpacking one byte past the limit, however small the packed data is.
            received += unpack.decompress(chunk, limit + 1 - len(received)) if unpack else chunk
            if len(received) > limit:
                raise _too_large(limit)
            if unpack and unpack.eof:
                break  # like browsers; what follows would only pile up in memory
    except zlib.error as error:
        raise _damaged() from error
    if unpack and received and not unpack.eof:
        raise _damaged()
    return bytes(received)


def _named(kind: str) -> str:
    """What a site calls something, unless it uses the place to address the reader."""
    return kind if _TYPE_NAME.fullmatch(kind) else "an unknown kind of file"


def _too_large(limit: int) -> FetchStopped:
    return FetchStopped(
        FetchOutcome.TOO_LARGE, f"This is larger than {limit / MEGABYTE:.0f} MB, the most we read."
    )


def _damaged() -> FetchStopped:
    return FetchStopped(FetchOutcome.UNREACHABLE, "The page arrived damaged or incomplete.")


def _seconds_until(header: str, now: datetime) -> float | None:
    """`Retry-After` is a number of seconds or a date."""
    if header.strip().isdecimal():
        return min(float(header), _LONGEST_WAIT)
    try:
        moment = parsedate_to_datetime(header)
    except ValueError, TypeError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return min(max(0.0, (moment - now).total_seconds()), _LONGEST_WAIT)
