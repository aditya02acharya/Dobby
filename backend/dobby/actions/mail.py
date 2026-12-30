"""Sending email over SMTP, and being exact about whether it was sent."""

import asyncio
import re
import smtplib
import ssl
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP as SMTP_POLICY
from email.utils import format_datetime
from urllib.parse import urlsplit

from dobby.core.characters import is_one_line, show_hidden
from dobby.core.config import Settings
from dobby.core.errors import Invalid
from dobby.gateway.presets import DEMO, preset_wanted

from .addresses import canonical_host
from .executors import EffectFailed, EffectUnknown

_LOCAL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}")
_POLICY = SMTP_POLICY.clone(cte_type="7bit")  # some servers still damage anything else
_SECONDS = 30  # for each step, and for each piece of the message
_ANSWER_SECONDS = 180  # servers look for viruses and spam before they answer
_PIECE = 100_000  # bytes, which even a slow line sends in time
_DEMONSTRATION_PORT = 2525  # as set in mock_gateway/Dockerfile
_TLS_PORT = 465  # encrypted from the first byte, unlike STARTTLS on the others


@dataclass(frozen=True)
class MailFile:
    name: str
    media_type: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class Letter:
    key: str  # becomes the Message-ID, so that a repeated letter can be recognised
    to: Sequence[str]
    subject: str
    body: str
    cc: Sequence[str] = ()
    bcc: Sequence[str] = ()
    files: Sequence[MailFile] = ()

    @property
    def recipients(self) -> list[str]:
        return list(dict.fromkeys([*self.to, *self.cc, *self.bcc]))


def read_address(written: str) -> str:
    """`ann@example.com`, with the domain as it is looked up.

    A name in front is refused, because it could show one person and reach another.
    """
    local, _, domain = written.strip().rpartition("@")
    if not _LOCAL.fullmatch(local) or "." not in domain:
        raise Invalid(
            f'"{show_hidden(written)[:200]}" is not an email address Dobby can use. Give the '
            "address alone, such as ann@example.com."
        )
    address = f"{local}@{canonical_host(domain)}"
    try:
        Address(addr_spec=address)
    except (ValueError, MessageError) as error:  # such as two dots in a row
        raise Invalid(f'"{address}" is not a valid email address.') from error
    return address


def demonstration_mail(settings: Settings) -> Settings:
    """With the demonstration, and no mail server of one's own, email goes to the one it brings.

    That server delivers nothing and says so. It refuses every address that could be real, so an
    email that somebody expects to arrive can never be reported as sent.
    """
    if preset_wanted(settings) != DEMO or settings.smtp_host or not settings.demo_gateway_url:
        return settings
    changed = {
        "smtp_host": urlsplit(settings.demo_gateway_url).hostname,
        "smtp_port": _DEMONSTRATION_PORT,
        "smtp_username": None,
        "smtp_password": None,
        "smtp_from": settings.smtp_from or "dobby@demonstration.example",
        "smtp_starttls": False,
    }
    return settings.model_copy(update=changed)


class Mailer:
    """The organisation's outgoing mail server."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @property
    def ready(self) -> bool:
        return bool(self._settings.smtp_host and self._settings.smtp_from)

    @property
    def sender(self) -> str:
        return self._settings.smtp_from or ""

    async def send(self, letter: Letter, at: datetime) -> str:
        """Hand the letter to the mail server, for every recipient or for none.

        Raises `EffectFailed` when it was certainly not sent and `EffectUnknown` when the
        connection broke at the one moment that leaves it open.
        """
        if not self.ready:
            raise EffectFailed("Email is not set up, so nothing was sent.")
        try:
            data = self._write(letter, at).as_bytes()
        except Exception as error:
            raise EffectFailed(
                f"The message could not be put together, so nothing was sent: {error}"
            ) from error
        return await asyncio.to_thread(self._deliver, letter, data)

    def _message_id(self, letter: Letter) -> str:
        return f"<{letter.key}@{self.sender.rpartition('@')[2].strip('> ')}>"

    def _write(self, letter: Letter, at: datetime) -> EmailMessage:
        message = EmailMessage(policy=_POLICY)
        if not is_one_line(letter.subject):
            raise ValueError("the subject has a line break")
        message["From"] = self.sender
        message["To"] = _header(letter.to)
        if letter.cc:
            message["Cc"] = _header(letter.cc)
        message["Subject"] = letter.subject
        message["Date"] = format_datetime(at)
        message["Message-ID"] = self._message_id(letter)
        message.set_content(letter.body)
        for file in letter.files:
            kind, _, subtype = file.media_type.partition("/")
            message.add_attachment(
                file.data,
                maintype=kind,
                subtype=subtype.partition(";")[0] or "octet-stream",
                filename=file.name,
            )
        return message

    def _deliver(self, letter: Letter, data: bytes) -> str:
        try:
            smtp = self._connect()
        except UnicodeError:  # its text would quote a character of the password
            raise EffectFailed(
                "Nothing was sent: the user name or password for the mail server has characters "
                "that signing in over SMTP cannot carry."
            ) from None
        except (OSError, smtplib.SMTPException) as error:
            raise EffectFailed(f"The mail server could not be used: {_reason(error)}") from error
        try:
            self._announce(smtp, letter)
            answer = _hand_over(smtp, data)
        finally:
            smtp.close()
        return (
            f"{self._settings.smtp_host} accepted the message for "
            f"{', '.join(letter.recipients)}. It answered “{answer}”. "
            f"Message-ID {self._message_id(letter)}."
        )

    def _connect(self) -> smtplib.SMTP:
        settings = self._settings
        host, port = settings.smtp_host or "", settings.smtp_port
        if port == _TLS_PORT:
            context = ssl.create_default_context()
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(host, port, timeout=_SECONDS, context=context)
        else:
            smtp = smtplib.SMTP(host, port, timeout=_SECONDS)
        try:
            if port != _TLS_PORT and settings.smtp_starttls:
                smtp.starttls(context=ssl.create_default_context())
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        except OSError, smtplib.SMTPException, UnicodeError:
            smtp.close()
            raise
        return smtp

    def _announce(self, smtp: smtplib.SMTP, letter: Letter) -> None:
        """Name the sender and every recipient. One refusal stops it, before any text is sent."""
        try:
            smtp.ehlo_or_helo_if_needed()
            answers = [(self.sender, *smtp.mail(self.sender))]
            answers += [(address, *smtp.rcpt(address)) for address in letter.recipients]
            refused = [f"{who} ({_text(why)})" for who, code, why in answers if code // 100 != 2]
            if refused:
                raise EffectFailed(
                    f"Nothing was sent to anyone, because the mail server refused "
                    f"{'; '.join(refused)}."
                )
            code, why = smtp.docmd("DATA")
        except (OSError, smtplib.SMTPException) as error:
            raise EffectFailed(f"The mail server broke off early: {_reason(error)}") from error
        if code != 354:
            raise EffectFailed(f"The mail server refused the message: {_text(why)}")


def _hand_over(smtp: smtplib.SMTP, data: bytes) -> str:
    """Send the text and then the line that ends it. A server must not deliver what was not ended,
    and from that line on only its answer says whether the message is on its way."""
    text = re.sub(rb"(?m)^\.", b"..", data)
    text += b"" if text.endswith(b"\r\n") else b"\r\n"
    try:
        for start in range(0, len(text), _PIECE):
            smtp.send(text[start : start + _PIECE])
    except (OSError, smtplib.SMTPException) as error:
        raise EffectFailed(
            "The connection to the mail server broke before it had the whole message, so nothing "
            f"was sent: {_reason(error)}"
        ) from error
    try:
        if smtp.sock is not None:
            smtp.sock.settimeout(_ANSWER_SECONDS)
        smtp.send(b".\r\n")
        code, answer = smtp.getreply()
    except (OSError, smtplib.SMTPException) as error:
        raise EffectUnknown(
            "The connection to the mail server broke after the message was handed over, so it may "
            "have been sent. Look in the sent mail, or ask a recipient."
        ) from error
    if code // 100 == 2:
        return _text(answer)
    if code // 100 in {4, 5}:
        raise EffectFailed(f"The mail server refused the message: {code} {_text(answer)}")
    raise EffectUnknown(f"The mail server gave an answer that makes no sense: {_text(answer)}")


def _header(addresses: Sequence[str]) -> list[Address]:
    return [Address(addr_spec=address) for address in addresses]


def _text(answer: bytes) -> str:
    return answer.decode("utf-8", "replace").replace("\n", " ")[:300]


def _reason(error: Exception) -> str:
    if isinstance(error, smtplib.SMTPResponseException):
        said = error.smtp_error
        return _text(said if isinstance(said, bytes) else str(said).encode())
    return str(error) or type(error).__name__
