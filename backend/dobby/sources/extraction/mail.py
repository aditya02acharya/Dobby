"""Mail messages. Files that came with one are handed back, to be kept as files of their own."""

import email
import email.policy
from datetime import UTC, datetime
from email.message import EmailMessage, MIMEPart
from email.utils import getaddresses, parsedate_to_datetime
from itertools import chain

from dobby.contract import Receipt

from .document import Attachment, Extracted, lacking
from .html import read_html
from .kinds import Given
from .plain import read_text, unify
from .words import count, joined
from .writer import TextFull, Writer, tidy

_HEADERS = ("From", "To", "Cc", "Date", "Subject")
_MOST_FILES = 50
_MOST_BYTES = 40 * 1024**2  # of all of them
_LOGO = 10_000  # bytes: a smaller picture in the text is decoration


def read_mail(given: Given) -> Extracted:
    with given.open() as file:
        message = email.message_from_binary_file(file, policy=email.policy.default)
    if not isinstance(message, EmailMessage) or not (message["From"] or message["Subject"]):
        return read_text(given)  # a log can begin in the same way
    attached, notes = _attachments(message)
    writer = Writer(given.until)
    try:
        for name in _HEADERS:
            if value := _header(message, name):
                writer.line(f"{name}: {value}")
        if attached:
            writer.line(f"Attached: {', '.join(each.name for each in attached)}")
        writer.line("")
        writer.line(_body(message, given.until))
    except TextFull:
        notes.append("The message is very long, and its end was not read.")
    what = "Mail message"
    if attached:
        what += f", {count(len(attached), 'attachment')}"
    return Extracted(
        text=writer.text,
        title=_header(message, "Subject"),
        author=_sender(message),
        published_at=_date(message),
        receipt=Receipt(what=what, missing=lacking(*notes)),
        attachments=attached,
    )


def _header(message: EmailMessage, name: str) -> str:
    try:
        return tidy(str(message[name] or ""))
    except Exception:  # noqa: BLE001 (the library raises anything over malformed ones)
        return ""


def _sender(message: EmailMessage) -> str:
    """The name, and the address only of somebody without one. It stands in the notes of what is
    made from the message, and those go to people whom the sender may not know."""
    sender = _header(message, "From")
    return ", ".join(name or address for name, address in getaddresses([sender])) or sender


def _date(message: EmailMessage) -> datetime | None:
    try:
        date = parsedate_to_datetime(_header(message, "Date"))
    except ValueError, TypeError:
        return None
    return date if date.tzinfo else date.replace(tzinfo=UTC)


def _body(message: EmailMessage, until: float) -> str:
    """With what some programs write after an attachment, which is a part of its own."""
    return "\n\n".join(filter(None, (_words(part, until).strip() for part in _texts(message))))


def _texts(part: EmailMessage) -> list[EmailMessage]:
    """The parts that make up the text. Of several versions of it, the plain one."""
    if not part.is_multipart():
        return [part] if _is_text(part) else []
    if part.get_content_maintype() == "message":
        return []
    found = [_texts(each) for each in _parts(part)]
    if part.get_content_subtype() == "alternative":
        found = sorted(filter(None, found), key=lambda version: _is_html(version[0]))[:1]
    return list(chain.from_iterable(found))


def _is_text(part: EmailMessage) -> bool:
    is_text = part.get_content_type() in ("text/plain", "text/html")
    return is_text and not part.is_attachment() and not _name(part)


def _is_html(part: MIMEPart) -> bool:
    return part.get_content_subtype() == "html"


def _words(part: EmailMessage, until: float) -> str:
    if _is_html(part):
        return read_html(Given(_bytes(part), charset=_charset(part), until=until)).text
    return unify(_bytes(part).decode(_charset(part) or "utf-8", "replace"))


def _charset(part: MIMEPart) -> str:
    named = part.get_content_charset() or ""
    try:
        "".encode(named or "utf-8")
    except LookupError:
        return ""
    return named


def _attachments(message: EmailMessage) -> tuple[list[Attachment], list[str]]:
    """Also of messages that are inside this one: each of those is a file with its own."""
    found: list[Attachment] = []
    left: list[str] = []
    size = 0
    for part in _leaves(message):
        if _is_text(part):
            continue
        name = _name(part) or _unnamed(part, len(found) + 1)
        data = _bytes(part)
        is_logo = part.get_content_maintype() == "image" and len(data) < _LOGO
        if not data or (is_logo and (part["Content-ID"] or not part.is_attachment())):
            continue
        size += len(data)
        if len(found) == _MOST_FILES or size > _MOST_BYTES:
            left.append(name)
            size -= len(data)
            continue
        found.append(Attachment.model_construct(name=name, data=data))
    if not left:
        return found, []
    named = joined(left[:3] if len(left) < 5 else [*left[:3], f"{len(left) - 3} more"])
    return found, [f"{named} could not be taken out of the message. Add them by themselves."]


def _leaves(message: EmailMessage) -> list[EmailMessage]:
    """The parts that hold something. A message inside is one of them, and is not opened."""
    leaves = []
    waiting = [message]
    while waiting:
        part = waiting.pop(0)
        if part.is_multipart() and part.get_content_maintype() != "message":
            waiting = _parts(part) + waiting
        else:
            leaves.append(part)
    return leaves


def _parts(part: EmailMessage) -> list[EmailMessage]:
    inner = part.get_payload()
    return [each for each in inner if isinstance(each, EmailMessage)] if part.is_multipart() else []


def _name(part: EmailMessage) -> str:
    try:
        return tidy(part.get_filename() or "")
    except Exception:  # noqa: BLE001 (the library raises anything over malformed ones)
        return ""


def _unnamed(part: EmailMessage, number: int) -> str:
    if part.get_content_maintype() == "message":
        inner = _message_in(part)
        subject = _header(inner, "Subject") if inner else ""
        return f"{subject[:80] or f'message {number}'}.eml"
    return f"attachment {number}.{part.get_content_subtype().rpartition('.')[2][:10]}"


def _bytes(part: MIMEPart) -> bytes:
    if inner := _message_in(part):
        return inner.as_bytes()
    data = part.get_payload(decode=True)
    return data if isinstance(data, bytes) else b""


def _message_in(part: MIMEPart) -> EmailMessage | None:
    if part.get_content_maintype() != "message":
        return None
    inner = part.get_payload()
    first = inner[0] if isinstance(inner, list) and inner else None
    return first if isinstance(first, EmailMessage) else None
