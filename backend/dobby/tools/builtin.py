"""What Dobby's own tools have in common."""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from dobby.contract import Permission, SourceMode, StrandRole, Verb

from .base import ToolContext

LEAD = frozenset({StrandRole.LEAD})
EVERY_AGENT = frozenset({StrandRole.LEAD, StrandRole.ASSISTANT})


class Arguments(BaseModel):
    """Unknown arguments are refused, so that the model learns the right names."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class BuiltIn:
    """Defaults of the `Tool` protocol. The description is in the prompt registry."""

    name: ClassVar[str]
    schema: ClassVar[type[BaseModel]]
    description: ClassVar[str] = ""
    verb: ClassVar[Verb] = Verb.INSPECT
    effect: ClassVar[bool] = False
    roles: ClassVar[frozenset[StrandRole]] = LEAD
    uses_web: ClassVar[bool] = False

    def available(self, ctx: ToolContext) -> bool:
        if ctx.role not in self.roles:
            return False
        if self.uses_web and ctx.limits.source_mode == SourceMode.SUPPLIED_ONLY:
            return False
        return ctx.limits.permissions.get(self.verb) != Permission.DENY
