"""What the lead can do about its assistants while they work."""

from typing import Literal

from pydantic import Field

from dobby.contract import Verb

from .base import ToolContext, ToolFailed, ToolResult
from .builtin import Arguments, BuiltIn
from .finishing import AssistantTeam


class DirectAssistantsArguments(Arguments):
    do: Literal["wait", "tell", "stop"]
    names: list[str] = Field(default=[], description="Titles of assistants, to tell or stop them.")
    text: str = Field(default="", max_length=4_000, description="What to tell them.")


class DirectAssistants(BuiltIn):
    name = "direct_assistants"
    schema = DirectAssistantsArguments
    verb = Verb.DRAFT  # so that calls of one turn run one after the other: tell, then wait

    def __init__(self, team: AssistantTeam) -> None:
        self._team = team

    async def __call__(self, ctx: ToolContext, args: DirectAssistantsArguments) -> ToolResult:
        if args.do != "wait" and not args.names:
            raise ToolFailed(f"Name the assistants to {args.do}, by their titles.")
        match args.do:
            case "tell":
                if not args.text.strip():
                    raise ToolFailed("Write in text what they should know.")
                return ToolResult(await self._team.tell(ctx, args.names, args.text.strip()))
            case "stop":
                await ctx.say("Stopping assistants")
                news = await self._team.stop(args.names)
            case _:
                await ctx.say("Waiting for its assistants")
                news = await self._team.wait()
        return ToolResult(news.text, {"reported": news.reported})
