"""The two tools with which an agent asks for an effect outside its workspace."""

from typing import ClassVar

from pydantic import Field

from dobby.contract import Permission, StrandRole, Verb
from dobby.tools.base import ToolContext, ToolResult
from dobby.tools.proposing import propose

from .email import EmailExecutor, EmailRequest
from .ledger import Actions
from .mail import Mailer
from .web_request import WebRequest, WebRequestExecutor

_REASON = "One sentence for the person who decides: why this, and why now."
_REPLACES = "The id of your earlier proposal that this one corrects."
_ONCE_MORE = (
    "True only when a person asked for something to be done again that has already been done."
)


class ProposeEmailArguments(EmailRequest):
    reason: str = Field(default="", max_length=1_000, description=_REASON)
    terms: str = Field(
        default="", max_length=2_000, description="Any price, date or promise the email commits to."
    )
    replaces_id: str | None = Field(default=None, description=_REPLACES)
    once_more: bool = Field(default=False, description=_ONCE_MORE)


class ProposeRequestArguments(WebRequest):
    reason: str = Field(default="", max_length=1_000, description=_REASON)
    terms: str = Field(
        default="", max_length=2_000, description="Any price, amount or condition this agrees to."
    )
    replaces_id: str | None = Field(default=None, description=_REPLACES)
    once_more: bool = Field(default=False, description=_ONCE_MORE)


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
    own = {"reason", "terms", "replaces_id", "once_more"}
    request = args.model_dump(exclude=own, exclude_unset=True)
    said = args.model_dump(include=own)
    return await propose(actions, ctx, tool, request, **said)
