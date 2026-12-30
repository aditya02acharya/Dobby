"""Showing people what an agent writes while it writes it. Nothing here is stored."""

from pydantic_core import from_json

from dobby.tools.base import ToolContext
from dobby.tools.delivering import find_deliverable
from dobby.tools.writing import WriteDeliverable

from .kit import Hold

_ENOUGH_NEW = 80  # characters
_SHARE_NEW = 0.02  # of what there is, so that a long text is not read again for every line


class Draft:
    """One answer in the making: what the model says, or the deliverable it is writing."""

    def __init__(self, hold: Hold, ctx: ToolContext) -> None:
        self._hold = hold
        self._ctx = ctx
        self._seen = 0
        self._filename = ""
        self._deliverable: dict[str, str] = {}

    async def on_text(self, text: str) -> None:
        await self._show(text)

    async def on_call(self, tool: str, arguments: str) -> None:
        enough = max(_ENOUGH_NEW, self._seen * _SHARE_NEW)
        if tool != WriteDeliverable.name or 0 <= len(arguments) - self._seen < enough:
            return
        self._seen = len(arguments)
        try:
            so_far = from_json(arguments, allow_partial="trailing-strings")
        except ValueError:
            return  # broken; the model hears about it when the call is complete
        if not isinstance(so_far, dict) or not isinstance(text := so_far.get("text"), str):
            return
        if isinstance(filename := so_far.get("filename"), str) and filename != self._filename:
            await self._found(filename)
        await self._show(text, **self._deliverable)

    async def _found(self, filename: str) -> None:
        self._filename = filename
        known = await find_deliverable(self._hold.kit.deliverables, self._ctx.job_id, filename)
        self._deliverable = {"filename": known.filename if known else filename}
        if known:
            self._deliverable["deliverable_id"] = known.id
        await self._ctx.say(f"Writing {known.title if known else filename}")

    async def _show(self, text: str, **about: str) -> None:
        data = {"strand_id": self._ctx.strand_id, "text": text, **about}
        await self._hold.kit.events.live(self._ctx.job_id, "draft", data)
