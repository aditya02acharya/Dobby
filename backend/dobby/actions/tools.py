"""The two tools with which an agent asks for an effect outside its workspace."""

from typing import Any, ClassVar

from pydantic import Field

from dobby.contract import ActionStatus, Permission, StrandRole, Verb
from dobby.tools.base import ToolContext, ToolResult

from .email import EmailExecutor, EmailRequest
from .ledger import Actions
from .mail import Mailer
from .web_request import WebRequest, WebRequestExecutor

_REASON = "One sentence for the person who decides: why this, and why now."
_REPLACES = "The id of your earlier proposal that this one corrects."


class ProposeEmailArguments(EmailRequest):
    reason: str = Field(default="", max_length=1_000, description=_REASON)
    terms: str = Field(
        default="", max_length=2_000, description="Any price, date or promise the email commits to."
    )
    replaces_id: str | None = Field(default=None, description=_REPLACES)


class ProposeRequestArguments(WebRequest):
    reason: str = Field(default="", max_length=1_000, description=_REASON)
    terms: str = Field(
        default="", max_length=2_000, description="Any price, amount or condition this agrees to."
    )
    replaces_id: str | None = Field(default=None, description=_REPLACES)


class ProposeEmail:
    """Only the lead sends anything: assistants read, and what they read must not write."""

    name = "propose_email"
    description = ""
    schema: ClassVar = ProposeEmailArguments
    verb = Verb.SHARE
    effect = True

    def __init__(self, actions: Actions, mailer: Mailer) -> None:
        self._actions = actions
        self._mailer = mailer

    def available(self, ctx: ToolContext) -> bool:
        return (
            self._mailer.ready
            and ctx.role == StrandRole.LEAD
            and ctx.limits.permissions.get(Verb.SHARE) != Permission.DENY
        )

    async def __call__(self, ctx: ToolContext, args: ProposeEmailArguments) -> ToolResult:
        await ctx.say("Preparing an email")
        return await _propose(self._actions, ctx, EmailExecutor.tool, args)


class ProposeRequest:
    name = "propose_request"
    description = ""
    schema: ClassVar = ProposeRequestArguments
    verb = Verb.CHANGE
    effect = True

    def __init__(self, actions: Actions) -> None:
        self._actions = actions

    def available(self, ctx: ToolContext) -> bool:
        """What it takes depends on the request, so it is left out only when nothing is left."""
        outside_effects = (Verb.SHARE, Verb.CHANGE, Verb.PUBLISH, Verb.SPEND)
        return ctx.role == StrandRole.LEAD and any(
            ctx.limits.permissions.get(verb) != Permission.DENY for verb in outside_effects
        )

    async def __call__(self, ctx: ToolContext, args: ProposeRequestArguments) -> ToolResult:
        await ctx.say("Preparing a request to another system")
        return await _propose(self._actions, ctx, WebRequestExecutor.tool, args)


async def _propose(
    actions: Actions,
    ctx: ToolContext,
    tool: str,
    args: ProposeEmailArguments | ProposeRequestArguments,
) -> ToolResult:
    request: dict[str, Any] = args.model_dump(
        exclude={"reason", "terms", "replaces_id"}, exclude_unset=True
    )
    action = await actions.propose(
        ctx.job_id,
        tool,
        request,
        reason=args.reason,
        terms=args.terms,
        strand_id=ctx.strand_id,
        replaces_id=args.replaces_id,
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
