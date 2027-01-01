"""How a tool asks for an effect outside: it proposes, and only what is approved is carried out."""

from typing import Any, Protocol

from dobby.contract import Action, ActionStatus

from .base import ToolContext, ToolResult

_DONE_BEFORE = "Nothing was proposed or done now, because this job has done the same before."
_HOW_TO_REPEAT = (
    "Only if a person has asked for it to be done again, propose it with once_more set to true."
)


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
        once_more: bool | None = None,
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
    once_more: bool | None = None,
) -> ToolResult:
    """Put it before a person, or carry it out at once if the limits say nobody need look.
    `once_more` is for a tool with which the agent can say that it means to repeat something."""
    action_id = ctx.record_id("act") if ctx.call_id else None
    action = await actions.propose(
        ctx.job_id,
        tool,
        request,
        reason=reason,
        terms=terms,
        strand_id=ctx.strand_id,
        replaces_id=replaces_id,
        once_more=once_more,
        action_id=action_id,
        epoch=ctx.epoch,
    )
    if action.status == ActionStatus.APPROVED:
        action = await actions.run(action.id)
    text = actions.reply(action)
    if action.status == ActionStatus.CONFIRMED and action_id not in (None, action.id):
        text = f"{text}\n{_DONE_BEFORE}{f' {_HOW_TO_REPEAT}' if once_more is not None else ''}"
    return ToolResult(
        text,
        {"action_id": action.id, "status": action.status},
        failed=action.status == ActionStatus.FAILED,
        action_id=action.id,
    )
