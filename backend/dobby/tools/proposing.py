"""How a tool asks for an effect outside: it proposes, and only what is approved is carried out."""

from typing import Any, Protocol

from dobby.contract import Action, ActionStatus

from .base import ToolContext, ToolResult


class Proposer(Protocol):
    """`actions.Actions`, as far as a tool needs it."""

    async def propose(
        self,
        job_id: str,
        tool: str,
        request: dict[str, Any],
        *,
        reason: str = "",
        terms: str = "",
        strand_id: str | None = None,
        replaces_id: str | None = None,
        action_id: str | None = None,
        epoch: int | None = None,
    ) -> Action: ...

    async def run(self, action_id: str) -> Action: ...

    def reply(self, action: Action) -> str: ...


async def propose(
    actions: Proposer,
    ctx: ToolContext,
    tool: str,
    request: dict[str, Any],
    *,
    reason: str = "",
    terms: str = "",
    replaces_id: str | None = None,
) -> ToolResult:
    """Put it before a person, or carry it out at once if the limits say nobody need look."""
    action = await actions.propose(
        ctx.job_id,
        tool,
        request,
        reason=reason,
        terms=terms,
        strand_id=ctx.strand_id,
        replaces_id=replaces_id,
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
