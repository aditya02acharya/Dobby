"""What a scripted model can tell from the conversation it is sent.

It keeps no state. Where it is in the job follows from the tool calls so far and their results,
read loosely: a number after "source", a marker such as [^c3], an address. Wording around them may
change without breaking the script.
"""

import re
from dataclasses import dataclass
from functools import cached_property

from ...request import ModelRequest, ToolResult
from . import story
from .story import Finding, Page

_ADDRESS = re.compile(r"https?://[^\s<>\"')\]]+")
_SOURCE = re.compile(r"\bsource (\d+)\b", re.IGNORECASE)
_MARKER = re.compile(r"\[\^c(\d+)\]")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NO_ONE = re.compile(r"\b(nobody|no one|no email|none|do not|don.t)\b", re.IGNORECASE)
_EARLIER_ROUNDS = "\nEarlier rounds, by the numbers"
_MOST_TRIES = 2  # of one step; then the script goes on without it


@dataclass(frozen=True)
class Seen:
    request: ModelRequest

    def results(self, tool: str, **having: object) -> list[ToolResult]:
        """Results of earlier calls to `tool` whose arguments had these values."""
        return [
            result
            for result in self.request.results(tool)
            if all(result.arguments.get(name) == value for name, value in having.items())
        ]

    def may_try(self, tool: str, **having: object) -> bool:
        """Whether the tool is on offer and this call has not been made too often."""
        offered = self.request.tool(tool) is not None and self.request.free_to_call
        return offered and len(self.results(tool, **having)) < _MOST_TRIES

    @cached_property
    def addresses(self) -> list[str]:
        """Every address a search has shown, in the order of their first appearance."""
        found = [
            address.rstrip(".,;")
            for result in self.request.results("search_web")
            for address in _ADDRESS.findall(result.text)
        ]
        return list(dict.fromkeys(found))

    def address(self, page: Page) -> str | None:
        return next((each for each in self.addresses if each.endswith(page.ending)), None)

    def source(self, page: Page) -> int | None:
        """The number the engine gave the page when it was opened."""
        address = self.address(page)
        for result in self.results("open_page", url=address) if address else []:
            if found := _SOURCE.search(result.text):
                return int(found[1])
        return None

    def text_of(self, page: Page) -> str:
        address = self.address(page)
        opened = self.results("open_page", url=address) if address else []
        return opened[-1].text if opened else ""

    def marker(self, statement: str) -> str:
        """The citation marker that `cite` returned for this statement, or nothing."""
        for result in reversed(self.results("cite", statement=statement)):
            if found := _MARKER.search(result.text):
                return found[0]
        return ""

    def claim_number(self, finding: Finding) -> int | None:
        found = _MARKER.search(self.marker(finding.statement))
        return int(found[1]) if found else None

    def stored_name(self, filename: str) -> str:
        """The file as the engine calls it, which may differ in case, spaces and hyphens."""
        loose = r"[\s_-]+".join(map(re.escape, re.split(r"[\s_-]+", filename)))
        results = "\n".join(result.text for result in self.request.results())
        found = re.search(loose, f"{results}\n{self.everything_told}", re.IGNORECASE)
        return found[0] if found else filename

    @property
    def receiver(self) -> str:
        """Who gets the email: the clerk, unless the person answered with another or with nobody."""
        for line in reversed(self.everything_told.splitlines()):
            _, asked, rest = line.partition(story.RECEIVER_QUESTION)
            answered = rest.replace(story.RECEIVER_ASSUMED, "")
            if asked and (_NO_ONE.search(answered) or _EMAIL.search(answered)):
                found = _EMAIL.search(answered)
                return found[0] if found else ""
        return story.CLERK

    @property
    def is_rehearsed(self) -> bool:
        return story.is_rehearsed(story.asked_in(self.everything_told))

    @property
    def is_later_round(self) -> bool:
        """The engine no longer shows the steps of the rounds before."""
        return _EARLIER_ROUNDS in self.everything_told

    @cached_property
    def told_since_handing_in(self) -> str:
        """What the engine and the person have said after the work was last handed in."""
        said: list[str] = []
        for message in self.request.messages:
            if any(call.name == "submit" for call in message.tool_calls):
                said = []
            elif message.role == "user":
                said.append(message.text)
        return "\n".join(said) if self.request.results("submit") else ""

    @property
    def everything_told(self) -> str:
        return "\n".join(m.text for m in self.request.messages if m.role == "user")
