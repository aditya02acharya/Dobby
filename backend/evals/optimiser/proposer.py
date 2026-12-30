"""Asking a model for a better wording, and accepting only one that can be used."""

import re
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import Field

from dobby.prompts.files import PromptFile, parse
from dobby.prompts.registry import render
from dobby.prompts.schemas import Answer
from dobby.prompts.template import BadPrompt
from evals.candidates import version_of
from evals.suites import Question

_MARKER = re.compile(r"\{\{[#/]?\w+\}\}")
_ATTEMPTS = 2
_LONGEST_EXAMPLE = 6_000  # characters of one part of a case


class Improvement(Answer):
    cause: str = Field(description="What in the current instructions made the cases go wrong.")
    instructions: str = Field(description="The complete new instructions.")


type Write = Callable[[Question], Improvement]


class Proposer:
    """What GEPA calls for a new wording. It returns the old one when the model has no usable idea,
    and GEPA then drops it because it is not better."""

    def __init__(self, original: PromptFile, write: Write, longest: int) -> None:
        self._original = original
        self._write = write
        self._longest = longest

    def __call__(
        self,
        candidate: dict[str, str],
        reflective_dataset: Mapping[str, Sequence[Mapping[str, Any]]],
        components_to_update: list[str],
    ) -> dict[str, str]:
        return {
            name: self._improve(candidate[name], reflective_dataset.get(name, []))
            for name in components_to_update
        }

    def _improve(self, current: str, examples: Sequence[Mapping[str, Any]]) -> str:
        problem = ""
        for _ in range(_ATTEMPTS):
            asked = render(
                _instructions(),
                {
                    "purpose": self._original.purpose,
                    "current": current,
                    "markers": " ".join(dict.fromkeys(_MARKER.findall(self._original.system))),
                    "examples": "\n\n".join(_told(example) for example in examples),
                    "longest": str(self._longest),
                    "problem": problem,
                },
            )
            proposed = self._write(Question(asked.text, asked.user)).instructions
            problem = self.objection(proposed)
            if not problem:
                return proposed
        return current

    def objection(self, words: str) -> str:
        """Why these instructions cannot be used, or nothing."""
        if len(words) > self._longest:
            return f"It has {len(words)} characters; {self._longest} are allowed."
        try:
            changed = with_instructions(self._original, words)
        except BadPrompt as problem:
            return problem.message
        return "" if changed.system else "It is empty."


def with_instructions(original: PromptFile, words: str) -> PromptFile:
    """The prompt with other instructions. The message with the material stays as it is."""
    if "=== user ===" in words:
        raise BadPrompt("The instructions must not contain the line that starts the user message.")
    changed = PromptFile(
        original.name, "", original.purpose, original.inputs, words.strip(), original.user
    )
    return original.with_body(changed.body, version_of(changed.body))


def longest_allowed(original: PromptFile) -> int:
    """Room for some more rules, but not for a collection of examples."""
    size = len(original.system)
    return max(size + 600, size * 3 // 2)


@cache
def _instructions() -> PromptFile:
    return parse(Path(__file__).with_name("improve_prompt.md").read_text(encoding="utf-8"))


def _told(example: Mapping[str, Any]) -> str:
    parts = (
        ("Asked", example["Inputs"]),
        ("Answered", example["Generated Outputs"]),
        ("Grader", example["Feedback"]),
    )
    return "\n".join(f"{name}: {_shortened(value)}" for name, value in parts)


def _shortened(value: Any) -> str:
    text = (
        "\n".join(str(part) for part in value.values()) if isinstance(value, dict) else str(value)
    )
    return text if len(text) <= _LONGEST_EXAMPLE else f"{text[:_LONGEST_EXAMPLE]} … (cut)"
