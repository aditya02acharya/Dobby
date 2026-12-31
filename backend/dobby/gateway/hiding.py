"""Keeping secrets that people hand over from the models.

What is looked for is found by its shape in what a person gave: the request, instructions, answers
and files. From then on it is replaced wherever it stands in a call, also where a program printed
it or a model quoted it. Programs in the sandbox see the real files.
"""

import asyncio
import json
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any

from dobby.core.secrets import is_varied
from dobby.store.blobs import Blobs
from dobby.store.session import Database

from .conversation import OWN_KEY
from .handed_secrets import HiddenValue, SecretReader, secrets_among, secrets_of_job
from .types import ModelCall, ToolSpec

_REMEMBERED_TEXTS = 20_000  # that have none of them
_LONG = 2_000  # characters: shorter texts are gone through faster than they are looked up
_SEALED = frozenset({"encrypted_content", "signature", "thought_signature"})  # by a provider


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
        for kind, parts in secrets_among(text):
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
