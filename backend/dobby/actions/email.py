"""The action of sending an email."""

from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field

from dobby.contract import Deliverable, Verb
from dobby.core.canonical import fingerprint
from dobby.core.characters import is_one_line, show_hidden
from dobby.core.clock import Clock
from dobby.core.config import Settings
from dobby.core.errors import Invalid, NotFound, Unavailable
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow

from .addresses import hosts_in, remarks
from .executors import CANNOT_TELL, Attachment, EffectFailed, Order, Prepared, Verification
from .mail import Letter, Mailer, MailFile, read_address
from .requests import read_request

_MOST_RECIPIENTS = 50
_MOST_FILES = 10
_LARGEST_TOTAL = 20_000_000  # bytes; many mail servers accept 25 MB after encoding


class EmailFile(BaseModel):
    """A deliverable to attach."""

    model_config = ConfigDict(extra="forbid")

    filename: str = Field(description="File name of a deliverable, such as report.md.")
    version: int | None = Field(default=None, ge=1, description="Leave out for the current one.")
    format: str = Field(default="", description="Such as docx or pdf. Empty means the usual one.")


class EmailRequest(BaseModel):
    """What the agent may choose. Everything else about the message is ours."""

    model_config = ConfigDict(extra="forbid")

    to: list[str] = Field(min_length=1, description="Addresses alone, such as ann@example.com.")
    cc: list[str] = Field(default=[], description="Others who receive a copy openly.")
    bcc: list[str] = Field(default=[], description="Others who receive a hidden copy.")
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=100_000, description="Plain text.")
    attachments: list[EmailFile] = Field(default=[], max_length=_MOST_FILES)


class Exported(Protocol):
    """`deliverables.ExportedFile`, as far as an email needs it."""

    @property
    def filename(self) -> str: ...

    @property
    def media_type(self) -> str: ...

    @property
    def sha256(self) -> str: ...


class Exporter(Protocol):
    """`deliverables.Deliverables`, as far as an email needs it."""

    async def of_job(self, job_id: str) -> list[Deliverable]: ...

    async def render(self, deliverable_id: str, version: int) -> int: ...

    async def export(self, deliverable_id: str, version: int, fmt: str) -> Exported: ...


@dataclass(frozen=True)
class _Chosen:
    """An attachment with what is needed to notice later that it is out of date."""

    file: Attachment
    note: dict[str, Any]


class EmailExecutor:
    tool = "email"

    def __init__(
        self,
        mailer: Mailer,
        deliverables: Exporter,
        blobs: Blobs,
        database: Database,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._mailer = mailer
        self._deliverables = deliverables
        self._blobs = blobs
        self._database = database
        self._clock = clock
        self._own_domains = settings.own_domains

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:
        wanted = read_request(EmailRequest, request)
        if not self._mailer.ready:
            raise Unavailable(
                "Email is not set up here, so nothing can be sent. Write the message as a "
                "deliverable instead, and say that a person has to send it."
            )
        if not is_one_line(wanted.subject):
            raise Invalid("The subject must be one line without control characters.")
        if "[^c" in wanted.body:
            raise Invalid(
                "Markers such as [^c12] mean nothing in an email. Name the source in words, or "
                "attach the deliverable that has the source notes."
            )
        to, cc, bcc = _once_each(wanted.to, wanted.cc, wanted.bcc)
        chosen = await self._attachments(job_id, wanted.attachments)
        everyone = [*to, *cc, *bcc]
        more = f" and {len(everyone) - 1} more" if len(everyone) > 1 else ""
        payload = {
            "from": self._mailer.sender,
            "to": to,
            "cc": cc,
            "bcc": bcc,
            "subject": wanted.subject,
            "body": wanted.body.replace("\r\n", "\n").replace("\r", "\n"),
            "attachments": [each.note for each in chosen],
        }
        files = tuple(each.file for each in chosen)
        destination = ", ".join(everyone)
        return Prepared(
            payload=payload,
            verb=Verb.SHARE,
            title=f"Email “{show_hidden(wanted.subject)}” to {everyone[0]}{more}",
            destination=destination,
            destination_note="; ".join(remarks(hosts_in(destination), self._own_domains)),
            preview=_preview(payload, files),
            definition=self._definition(),
            attachments=files,
        )

    async def objection(self, order: Order) -> str | None:
        if order.definition != self._definition():
            return "The address that email is sent from has changed. Propose it again."
        async with self._database.session() as session:
            for note in order.payload["attachments"]:
                row = await session.get(DeliverableRow, note["deliverable_id"])
                if row is None:
                    return f"{note['title']} no longer exists. Propose it again without it."
                if row.current_version != note["newest"] or row.stale_reason:
                    return (
                        f"{note['title']} changed after this was proposed. Propose it again with "
                        "the version that should be sent."
                    )
        return None

    async def execute(self, order: Order) -> str:
        payload = order.payload
        try:
            files = [
                MailFile(file.name, file.media_type, await self._blobs.get(file.sha256))
                for file in order.attachments
            ]
        except (NotFound, Unavailable) as error:
            raise EffectFailed(f"{error.message} Nothing was sent.") from error
        letter = Letter(
            key=order.action_id,
            to=payload["to"],
            cc=payload["cc"],
            bcc=payload["bcc"],
            subject=payload["subject"],
            body=payload["body"],
            files=files,
        )
        return await self._mailer.send(letter, self._clock.now())

    async def verify(self, order: Order) -> Verification:  # noqa: ARG002 - SMTP cannot be asked
        return CANNOT_TELL

    def _definition(self) -> str:
        return fingerprint({"tool": self.tool, "revision": 1, "from": self._mailer.sender})

    async def _attachments(self, job_id: str, wanted: list[EmailFile]) -> list[_Chosen]:
        known = {each.filename: each for each in await self._deliverables.of_job(job_id)}
        chosen = []
        for each in wanted:
            deliverable = known.get(each.filename)
            if deliverable is None:
                names = ", ".join(known) or "none yet"
                raise Invalid(
                    f'There is no deliverable called "{each.filename}". Deliverables: {names}.'
                )
            chosen.append(await self._export(deliverable, each))
        if sum(each.file.size_bytes for each in chosen) > _LARGEST_TOTAL:
            raise Invalid(
                f"The attachments are larger than {_LARGEST_TOTAL // 1_000_000} MB together. "
                "Attach fewer of them."
            )
        return chosen

    async def _export(self, deliverable: Deliverable, wanted: EmailFile) -> _Chosen:
        if deliverable.stale_reason:
            raise Invalid(
                f"{deliverable.filename} is out of date: {deliverable.stale_reason} Update it "
                "before sending it."
            )
        version = wanted.version or deliverable.current_version
        if version not in {each.number for each in deliverable.versions}:
            raise Invalid(f"{deliverable.filename} has no version {version}.")
        fmt = wanted.format.lower().removeprefix(".") or next(iter(deliverable.formats), "")
        if fmt == "pdf":  # it is made from the pages, which have to be those of this moment
            await self._deliverables.render(deliverable.id, version)
        exported = await self._deliverables.export(deliverable.id, version, fmt)
        file = Attachment(
            name=exported.filename,
            media_type=exported.media_type,
            size_bytes=len(await self._blobs.get(exported.sha256)),
            sha256=exported.sha256,
        )
        note = {
            "deliverable_id": deliverable.id,
            "title": deliverable.title,
            "version": version,
            "newest": deliverable.current_version,  # a later one ends the approval
            "format": fmt,
        }
        return _Chosen(file, note)


def _once_each(*groups: list[str]) -> list[list[str]]:
    """Each address once, in the first group that names it."""
    seen: set[str] = set()
    result = []
    for group in groups:
        addresses = [address for address in map(read_address, group) if address not in seen]
        addresses = list(dict.fromkeys(addresses))
        seen.update(addresses)
        result.append(addresses)
    if len(seen) > _MOST_RECIPIENTS:
        raise Invalid(f"An email can go to {_MOST_RECIPIENTS} addresses at most.")
    return result


def _preview(payload: dict[str, Any], files: tuple[Attachment, ...]) -> str:
    lines = [f"From: {payload['from']}", f"To: {', '.join(payload['to'])}"]
    if payload["cc"]:
        lines.append(f"Cc: {', '.join(payload['cc'])}")
    if payload["bcc"]:
        lines.append(f"Hidden copy to: {', '.join(payload['bcc'])}")
    lines.append(f"Subject: {show_hidden(payload['subject'])}")
    lines += [
        f"Attached: {file.name} (version {note['version']} of “{note['title']}”, "
        f"{file.size_bytes:,} bytes)"
        for file, note in zip(files, payload["attachments"], strict=True)
    ]
    return "\n".join([*lines, "", show_hidden(payload["body"])])
