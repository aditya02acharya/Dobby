"""Which secrets the material of a job holds, found by their form."""

import asyncio
import html
import json
from collections import OrderedDict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

from sqlalchemy import select

from dobby.core.secrets import (
    MOST_AS_WRITTEN,
    PRIVATE_KEY,
    as_written,
    find_secrets,
    is_varied,
    key_lines,
)
from dobby.sources.projects import MOST_SEARCHED, read_members
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import ClauseRow, CommandRow, FileRow, JobFileRow, JobRow, QuestionRow

_REMEMBERED_SECRETS = 500  # texts and files whose secrets are known
type _Secret = tuple[str, tuple[str, ...]]  # its kind, and its parts as in `HiddenValue`


@dataclass(frozen=True)
class HiddenValue:
    """A secret with everything that has to go. A private key is hidden line by line, so that line
    numbers or the marks of a diff between them do not uncover it."""

    where: str  # "A", or "the request"
    kind: str
    parts: tuple[str, ...]
    label: str  # what stands in its place
    shown: bool = False  # a person let the models see it
    file_id: str | None = None

    def forms(self) -> list[str]:
        """Also as it stands inside JSON, a page or an address, or as it came out of one."""
        found = dict.fromkeys(
            form
            for part in self.parts
            for form in (
                part,
                json.dumps(part)[1:-1],
                json.dumps(part, ensure_ascii=False)[1:-1],
                html.escape(part),
                quote(part, safe=""),
                unquote(part) if is_varied(unquote(part)) else part,
            )
        )
        return list(found)


@dataclass(frozen=True)
class _Said:
    """Something of the job in which secrets may stand, in the order in which it was said."""

    at: datetime
    order: tuple[int, int, str]
    where: str
    secrets: Sequence[_Secret]
    shown: bool = False
    file_id: str | None = None


class SecretReader:
    """Finds the secrets in what people gave. The database knows only kind and place of those in
    files, so they are found again in the contents, and the values are kept in memory only."""

    def __init__(self, blobs: Blobs) -> None:
        self._blobs = blobs
        self._known: OrderedDict[str, list[_Secret]] = OrderedDict()

    def in_text(self, text: str) -> list[_Secret]:
        if (known := self._remembered(text)) is not None:
            return known
        return self._remember(text, secrets_among(text))

    async def in_file(self, file: FileRow) -> list[_Secret]:
        if (known := self._remembered(file.id)) is not None:
            return known
        path = self._blobs.path(file.sha256)
        members = {each["member"] for each in file.receipt["secrets"]} - {""}
        if members:
            found = await asyncio.to_thread(_in_members, path, members)
        else:  # the same two that were searched when the file arrived
            text = await self._blobs.get_text(file.text_sha256) if file.text_sha256 else ""
            found = await asyncio.to_thread(
                lambda: secrets_among(text) + secrets_among(_source(path))
            )
        return self._remember(file.id, found)

    def _remembered(self, key: str) -> list[_Secret] | None:
        if key in self._known:
            self._known.move_to_end(key)
        return self._known.get(key)

    def _remember(self, key: str, found: list[_Secret]) -> list[_Secret]:
        self._known[key] = found
        if len(self._known) > _REMEMBERED_SECRETS:
            self._known.popitem(last=False)
        return found


async def secrets_of_job(
    database: Database, job_id: str, reader: SecretReader
) -> list[HiddenValue]:
    """Every secret that people gave to this job, numbered in the order in which they came.

    A number never changes while the job lives, because it stands in what models were sent before.
    So what was removed, replaced or shown keeps its place.
    """
    async with database.session() as session:
        job = await session.get(JobRow, job_id)
        if job is None:
            return []
        items = await session.execute(
            select(JobFileRow, FileRow)
            .join(FileRow, FileRow.id == JobFileRow.file_id)
            .where(JobFileRow.job_id == job_id)
        )
        files = items.all()
        commands = (
            await session.scalars(select(CommandRow).where(CommandRow.job_id == job_id))
        ).all()
        questions = (
            await session.scalars(select(QuestionRow).where(QuestionRow.job_id == job_id))
        ).all()
        lines = (
            await session.scalars(
                select(ClauseRow).where(ClauseRow.job_id == job_id).order_by(ClauseRow.number)
            )
        ).all()
    # Reading a large project takes longer than the database keeps an idle connection.
    said = [_Said(job.created_at, (0, 0, ""), "the request", reader.in_text(job.request))]
    for row, file in files:
        if file.receipt.get("secrets"):
            order = (1, len(row.letter), row.letter)
            found = await reader.in_file(file)
            said.append(_Said(row.added_at, order, row.letter, found, row.show_secrets, file.id))
    for command in commands:
        texts = reader.in_text(f"{command.text}\n{command.passage}")
        said.append(_Said(command.at, (2, command.number, ""), "an instruction", texts))
    for question in questions:
        if question.answer and question.answered_at:
            texts = reader.in_text(question.answer)
            order = (3, question.number, "")
            said.append(_Said(question.answered_at, order, "an answer", texts))
    hidden = _numbered(sorted(said, key=lambda each: (each.at, each.order)))
    known = {part for each in hidden for part in each.parts}
    # A line that a person wrote has no time of its own, so it is named by its own number.
    for line in lines:
        for kind, parts in reader.in_text(line.text):
            if not known.issuperset(parts):
                label = f"[hidden in line {line.number}]"
                hidden.append(HiddenValue(f"line {line.number}", kind, parts, label))
    return hidden


def _numbered(said: Sequence[_Said]) -> list[HiddenValue]:
    """The same secret in two places is one, and hidden unless it is shown in every one of them."""
    hidden: dict[tuple[str, ...], HiddenValue] = {}
    for each in said:
        for kind, parts in each.secrets:
            if first := hidden.get(parts):
                hidden[parts] = replace(first, shown=first.shown and each.shown)
                continue
            label = f"[hidden {len(hidden) + 1}]"
            hidden[parts] = HiddenValue(each.where, kind, parts, label, each.shown, each.file_id)
    return list(hidden.values())


def _in_members(path: Path, members: Collection[str]) -> list[_Secret]:
    """In the order of their paths, which gives each its number."""
    texts = read_members(path, most=MOST_SEARCHED, wanted=members.__contains__)
    found = {name: secrets_among(data.decode("utf-8", "replace")) for name, data in texts}
    return [secret for name in sorted(found) for secret in found[name]]


def _source(path: Path) -> str:
    with path.open("rb") as file:
        return as_written(file.read(MOST_AS_WRITTEN))


def secrets_among(text: str) -> list[_Secret]:
    found = []
    for each in find_secrets(text):
        value = text[each.start : each.end]
        parts = tuple(key_lines(value)) if each.kind == PRIVATE_KEY else (value,)
        found.append((each.kind, parts))
    return found
