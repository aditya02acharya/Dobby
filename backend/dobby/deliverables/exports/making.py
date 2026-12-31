"""Has finished files made in a child process, so that one that is damaged, hostile or huge ends
there and holds up nobody."""

import asyncio
import json
import pickle
from weakref import WeakValueDictionary

from dobby.core.canonical import sha256
from dobby.core.errors import Invalid
from dobby.core.limited import LimitedProcess
from dobby.deliverables.formats import ending

from .exporter import OPENED, Exported, ExportIncomplete, Original, export
from .label import Label

_CHILD = "dobby.deliverables.exports.child"
_LARGEST = 256 * 1024 * 1024  # bytes of a finished file
_TOO_MUCH = (
    "{name} could not be made, because it takes more time or memory than one file may. Split it, "
    "or leave something out."
)
_DAMAGED = "{name} could not be made: something in it is damaged, or not as it should be."


class Making:
    def __init__(self, *, seconds: int = 60) -> None:
        self._process = LimitedProcess(seconds=seconds, longest_answer=_LARGEST)
        self._files: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    async def make(self, original: Original, fmt: str) -> Exported:
        """Raises `Invalid` or `ExportIncomplete`, in words for whoever wants the file."""
        own = ending(original.filename)
        if own not in OPENED:
            return export(original, fmt)  # as it is
        name = original.filename if own == f".{fmt}" else f"{original.filename} as {fmt}"
        about, data = await self._ask(original, fmt, name=name)
        return Exported(data, about["filename"], about["media_type"], about["notes"])

    async def labelled(self, pdf: bytes, label: Label) -> bytes:
        _, data = await self._ask(pdf, label, name="The PDF")
        return data

    async def _ask(self, given: Original | bytes, wanted: str | Label, *, name: str) -> tuple:
        file = sha256(given if isinstance(given, bytes) else given.data)
        # One at a time of each file: who asks for a slow one again and again must not take up
        # every process there is.
        async with self._files.setdefault(file, asyncio.Lock()):
            answer = await self._process.run(_CHILD, pickle.dumps((given, wanted)))
        if answer is None:
            raise Invalid(_TOO_MUCH.format(name=name))
        line, _, data = answer.partition(b"\n")
        about = json.loads(line)
        match about.get("refused"):
            case None:
                return about, data
            case "damaged":
                raise Invalid(_DAMAGED.format(name=name))
            case ExportIncomplete.code:
                raise ExportIncomplete(about["message"])
        raise Invalid(about["message"])
