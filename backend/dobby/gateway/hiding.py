"""Keeping secrets that people hand over from the models.

What is looked for is found by its shape in what a person gave: the request, instructions, answers
and files. From then on it is replaced wherever it stands in a call, also where a program printed
it or a model quoted it. Programs in the sandbox see the real files.
"""

import asyncio
import html
import json
from collections import OrderedDict
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any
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

from .conversation import OWN_KEY
from .types import ModelCall, ToolSpec

_REMEMBERED_SECRETS = 500  # texts and files whose secrets are known
_REMEMBERED_TEXTS = 20_000  # that have none of them
_LONG = 2_000  # characters: shorter texts are gone through faster than they are looked up
_SEALED = frozenset({"encrypted_content", "signature", "thought_signature"})  # by a provider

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
        return self._remember(text, _secrets(text))

    async def in_file(self, file: FileRow) -> list[_Secret]:
        if (known := self._remembered(file.id)) is not None:
            return known
        path = self._blobs.path(file.sha256)
        members = {each["member"] for each in file.receipt["secrets"]} - {""}
        if members:
            found = await asyncio.to_thread(_in_members, path, members)
        else:  # the same two that were searched when the file arrived
            text = await self._blobs.get_text(file.text_sha256) if file.text_sha256 else ""
            found = await asyncio.to_thread(lambda: _secrets(text) + _secrets(_source(path)))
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
    found = {name: _secrets(data.decode("utf-8", "replace")) for name, data in texts}
    return [secret for name in sorted(found) for secret in found[name]]


def _source(path: Path) -> str:
    with path.open("rb") as file:
        return as_written(file.read(MOST_AS_WRITTEN))


def _secrets(text: str) -> list[_Secret]:
    found = []
    for each in find_secrets(text):
        value = text[each.start : each.end]
        parts = tuple(key_lines(value)) if each.kind == PRIVATE_KEY else (value,)
        found.append((each.kind, parts))
    return found


class Hiding:
    def __init__(self, database: Database, blobs: Blobs) -> None:
        self._database = database
        self._reader = SecretReader(blobs)
        self._clean: OrderedDict[tuple[int, int], None] = OrderedDict()

    async def of(self, call: ModelCall) -> ModelCall:
        """The same call without the secrets of its job.

        A call that belongs to no job, such as one that learns from it, is searched itself.
        """
        if call.job_id is None:
            return await asyncio.to_thread(_without_any, call)
        values = await secrets_of_job(self._database, call.job_id, self._reader)
        remover = _Remover([each for each in values if not each.shown])
        if not remover.forms:
            return call
        return await asyncio.to_thread(_changed, call, self._remembering(remover))

    def _remembering(self, remover: _Remover) -> Callable[[str], str]:
        """Remembers long texts without a secret, because a conversation is sent again and again."""
        which = hash(tuple(remover.forms))

        def without(text: str) -> str:
            key = (which, hash(text)) if len(text) >= _LONG else None
            if key in self._clean:
                return text
            changed = remover.without(text)
            if key and changed is text:
                self._clean[key] = None
                while len(self._clean) > _REMEMBERED_TEXTS:
                    self._clean.popitem(last=False)
            return changed

        return without


def _without_any(call: ModelCall) -> ModelCall:
    seen: dict[tuple[str, ...], HiddenValue] = {}

    def collect(text: str) -> str:
        for kind, parts in _secrets(text):
            seen.setdefault(parts, HiddenValue("", kind, parts, f"[hidden {len(seen) + 1}]"))
        return text

    _changed(call, collect)
    if not seen:
        return call
    return _changed(call, _Remover(list(seen.values())).without)


class _Remover:
    def __init__(self, values: Sequence[HiddenValue]) -> None:
        forms = [(form, each.label) for each in values for form in each.forms()]
        # The longest first: one can contain another, whose removal would leave the rest of it.
        self.forms = sorted(forms, key=lambda pair: len(pair[0]), reverse=True)
        self._halves = [
            (form, half, label)
            for form, label in self.forms
            for half in (form[: len(form) // 2], form[len(form) // 2 :])
            if is_varied(half)  # and does not take an ordinary word out of every sentence
        ]

    def without(self, text: str) -> str:
        for form, label in self.forms:
            if form in text:
                text = text.replace(form, label)
        for form, half, label in self._halves:
            if half in text:
                text = _without_pieces(text, form, half, label)
        return text


def _without_pieces(text: str, form: str, half: str, label: str) -> str:
    """Without what is left of `form` where a tool showed only a part of a text, or where a long
    line was broken. One of the two pieces holds a whole half of it."""
    before = form.index(half)
    kept = []
    done = 0
    while (at := text.find(half, done)) >= 0:
        start, end = at, at + len(half)
        for said, meant in zip(
            reversed(text[max(done, at - before) : at]), reversed(form[:before]), strict=False
        ):
            if said != meant:
                break
            start -= 1
        for said, meant in zip(
            text[end : end + len(form)], form[before + len(half) :], strict=False
        ):
            if said != meant:
                break
            end += 1
        kept += [text[done:start], label]
        done = end
    return "".join([*kept, text[done:]])


def _changed(call: ModelCall, without: Callable[[str], str]) -> ModelCall:
    """Every string of the call that leaves, with `without` applied to it."""
    return replace(
        call,
        system=without(call.system),
        messages=[_message(each, without) for each in call.messages],
        tools=[
            ToolSpec(tool.name, without(tool.description), _inside(tool.parameters, without))
            for tool in call.tools
        ],
    )


def _message(message: dict[str, Any], without: Callable[[str], str]) -> dict[str, Any]:
    changed = {key: value for key, value in message.items() if key != OWN_KEY}
    changed = _inside(changed, without)
    if notes := message.get(OWN_KEY):  # its author is what decides who may see the rest
        changed[OWN_KEY] = notes | (
            {"items": _inside(notes["items"], without)} if notes.get("items") else {}
        )
    return changed


def _inside(value: Any, without: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return without(value)
    if isinstance(value, dict):
        return {
            key: each
            if key in _SEALED
            else _arguments(each, without)
            if key == "arguments" and isinstance(each, str)
            else _inside(each, without)
            for key, each in value.items()
        }
    if isinstance(value, list):
        pairs = [(each, _inside(each, without)) for each in value]
        # A thought under a seal is refused once a word in it is another, so it goes as a whole.
        return [new for old, new in pairs if new == old or not _is_sealed(old)]
    return value


def _is_sealed(value: Any) -> bool:
    return isinstance(value, dict) and any(value.get(key) for key in _SEALED)


def _arguments(text: str, without: Callable[[str], str]) -> str:
    """Of a tool call: JSON, in which a value may be written in another way than in its file."""
    try:
        given = json.loads(text)
    except ValueError:
        return without(text)
    changed = _inside(given, without)
    return without(text if changed == given else json.dumps(changed, ensure_ascii=False))
