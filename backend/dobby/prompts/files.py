"""Prompt files as they ship: `text/<name>.md`, front matter first.

    ---
    name: support_review
    version: 1
    purpose: Judge whether one cited passage supports one claim.
    inputs: claim, passage
    ---
    What the model is told, always the same.
    === user ===
    What this call is about: {{claim}} {{passage}}

The part after `=== user ===` is optional. It becomes the user message, so that a gateway can cache
the instructions, and so that text from outside stays out of the system message.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .template import BadPrompt, inputs_of

TEXT = Path(__file__).parent / "text"
_USER_PART = "\n=== user ===\n"
_FIELDS = {"name", "version", "purpose", "inputs"}
_VERSION = re.compile(r"[\w.-]+")  # it is part of file names


@dataclass(frozen=True)
class PromptFile:
    name: str
    version: str
    purpose: str
    inputs: frozenset[str]
    system: str
    user: str = ""

    @property
    def body(self) -> str:
        """The text without front matter. This is what a stored version keeps."""
        return self.system + (f"\n{_USER_PART}\n{self.user}" if self.user else "")

    def with_body(self, body: str, version: str) -> PromptFile:
        """The same prompt with other words. It must use exactly the same inputs, and must not
        move one from the user message into the instructions, where a source could give orders."""
        system, user = split_body(body)
        if not system:
            raise BadPrompt(f"The prompt {self.name} needs instructions.")
        used = inputs_of(system) | inputs_of(user)
        if used != self.inputs:
            differs = ", ".join(sorted(used ^ self.inputs))
            raise BadPrompt(
                f"This version of {self.name} does not use the agreed inputs: {differs}."
            )
        if self.system and (moved := inputs_of(system) - inputs_of(self.system)):
            raise BadPrompt(
                f"This version of {self.name} puts material into the instructions: "
                f"{', '.join(sorted(moved))}. It belongs in the user message."
            )
        return PromptFile(self.name, version, self.purpose, self.inputs, system, user)


def split_body(body: str) -> tuple[str, str]:
    system, _, user = f"\n{body}".partition(_USER_PART)
    return system.strip(), user.strip()


def parse(content: str) -> PromptFile:
    _, _, rest = content.partition("---\n")
    head, closed, body = rest.partition("\n---\n")
    if not content.startswith("---\n") or not closed:
        raise BadPrompt("A prompt file starts with front matter between two lines of `---`.")
    fields = {
        key.strip(): value.strip()
        for key, _, value in (line.partition(":") for line in head.splitlines())
    }
    if set(fields) != _FIELDS:
        raise BadPrompt(f"Front matter needs exactly these fields: {', '.join(sorted(_FIELDS))}.")
    declared = frozenset(name.strip() for name in fields["inputs"].split(",") if name.strip())
    blank = PromptFile(fields["name"], "", fields["purpose"], declared, "")
    prompt = blank.with_body(body, fields["version"])
    if not _VERSION.fullmatch(prompt.version):
        raise BadPrompt(f"The prompt {prompt.name} needs a version, such as 2 or 2-short.")
    return prompt


@cache
def shipped() -> dict[str, PromptFile]:
    """Every prompt that ships with this release, by name."""
    prompts = {}
    for path in sorted(TEXT.glob("*.md")):
        prompt = parse(path.read_text(encoding="utf-8"))
        if prompt.name != path.stem:
            raise BadPrompt(f"{path.name} calls itself {prompt.name}.")
        prompts[prompt.name] = prompt
    return prompts
