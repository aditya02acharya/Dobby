"""The action of opening a web address that the agent made up after reading private material.

Reading a page changes nothing there. But the address itself is sent, and an address composed by
an agent that has read private material can carry it out, for example in the query. So this one
kind of reading is an effect outside, and a person sees the address in full before it is used.
"""

from typing import Any
from urllib.parse import parse_qsl, urldefrag, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from dobby.contract import ActionStatus, StrandRole, Verb
from dobby.core.canonical import fingerprint
from dobby.core.characters import show_hidden
from dobby.core.config import Settings
from dobby.core.errors import Invalid
from dobby.sources.addresses import AddressRefused, read_target
from dobby.sources.library import Sources
from dobby.tools.base import ToolContext, ToolFailed, ToolResult

from .addresses import remarks
from .executors import CANNOT_TELL, EffectFailed, Order, Prepared, Verification
from .figures import OPENS_A_PAGE
from .ledger import Actions
from .policy import Policy
from .requests import read_request

_WHY = (
    "The agent put this address together itself, after this job had read private material. It "
    "is not in the request, in a search result or on a page that was read. Everything in the "
    "address reaches whoever runs that site, so check that it holds nothing that should stay here."
)
_DEFINITION = fingerprint({"tool": "open_page", "sends": "the address, with a GET request"})


class Opening(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=4_000)


class OpeningExecutor:
    tool = OPENS_A_PAGE

    def __init__(self, sources: Sources, policy: Policy, settings: Settings) -> None:
        self._sources = sources
        self._policy = policy
        self._own_domains = settings.own_domains

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:  # noqa: ARG002
        url = urldefrag(read_request(Opening, request).url.strip()).url
        try:
            host = read_target(url).host
        except AddressRefused as error:
            raise Invalid(str(error)) from error
        return Prepared(
            payload={"url": url},
            verb=Verb.SHARE,
            title=f"Open a page on {host}",
            destination=url,
            destination_note="; ".join(remarks([host], self._own_domains)),
            preview=_preview(url),
            definition=_DEFINITION,
        )

    async def objection(self, order: Order) -> str | None:
        return None if order.definition == _DEFINITION else "How pages are opened has changed."

    async def execute(self, order: Order) -> str:
        """A page that could not be read can be asked for again: reading twice harms nobody."""
        limits = await self._policy.effective(order.job_id)
        opened = await self._sources.open_web(
            order.job_id, order.payload["url"], limits=limits, agreed=True
        )
        if opened.source is None:
            raise EffectFailed(f"{opened.message} Nothing was read.")
        source = opened.source
        note = f" {opened.message}" if opened.message else ""
        return (
            f"The page is source {source.number}. Read it with read_source, source "
            f"{source.number}.{note}"
        )

    async def verify(self, order: Order) -> Verification:  # noqa: ARG002 - the site keeps no record
        return CANNOT_TELL


async def ask_to_open(actions: Actions, ctx: ToolContext, url: str) -> ToolResult:
    """Put the address before a person, and open it at once if the limits say nobody need look."""
    if ctx.role != StrandRole.LEAD:  # assistants read; only the lead asks for effects outside
        raise ToolFailed(
            "This job has read private material, and this address is not one it was given, so a "
            "person would have to agree. Use addresses from search results and from pages you "
            "have read, or name this one in your findings for the lead."
        )
    action = await actions.propose(
        ctx.job_id,
        OpeningExecutor.tool,
        {"url": url},
        strand_id=ctx.strand_id,
        action_id=ctx.record_id("act") if ctx.call_id else None,
        epoch=ctx.epoch,
    )
    if action.status == ActionStatus.APPROVED:
        action = await actions.run(action.id)
    return ToolResult(
        actions.reply(action),
        {"action_id": action.id, "status": action.status},
        failed=action.status == ActionStatus.FAILED,
        action_id=action.id,
    )


def _preview(url: str) -> str:
    """The address taken apart, so that what its query carries can be read."""
    parts = urlsplit(url)
    lines = [f"GET {show_hidden(url)}"]
    query = parse_qsl(parts.query, keep_blank_values=True)
    if query:
        lines += ["", "It carries:"]
        lines += [f"  {show_hidden(name)} = {show_hidden(value)}" for name, value in query]
    return "\n".join([*lines, "", _WHY])
