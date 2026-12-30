"""Filling a prompt with values, and nothing more.

- `{{name}}` is replaced by the value.
- `{{#name}}…{{/name}}` is kept only when the value is not blank.

Values are never read as templates. A value cannot close a tag that the template opened, so text
from a source stays inside the `<source>` that marks it as a source.
"""

import re
from collections.abc import Mapping

from dobby.core.errors import DobbyError

_SLOT = re.compile(r"\{\{(\w+)\}\}")
_SECTION = re.compile(r"\{\{#(\w+)\}\}\n?(.*?)\{\{/\1\}\}\n?", re.DOTALL)
_BRACES = re.compile(r"\{\{[^{}]*\}\}")
_CLOSING_TAG = re.compile(r"</([a-z_]+)>")
_BLANK_LINES = re.compile(r"\n{3,}")


class BadPrompt(DobbyError):
    """A prompt text, or the values for it, do not fit together. A mistake in code or in a file."""

    code = "bad_prompt"


def inputs_of(template: str) -> frozenset[str]:
    """The names a template uses. Raises when a marker is not one we know."""
    names = {name for name, _ in _SECTION.findall(template)}
    unmarked = _SECTION.sub(lambda match: match[2], template)
    if _SECTION.search(unmarked):
        raise BadPrompt("Sections of a prompt cannot contain other sections.")
    names |= set(_SLOT.findall(unmarked))
    if stray := _BRACES.search(_SLOT.sub("", unmarked)):
        raise BadPrompt(f"The prompt contains {stray[0]}, which is not a valid marker.")
    return frozenset(names)


def fill(template: str, values: Mapping[str, str]) -> str:
    tags = set(_CLOSING_TAG.findall(template))
    safe = {name: _contain(value, tags) for name, value in values.items()}
    chosen = _SECTION.sub(lambda match: match[2] if values[match[1]].strip() else "", template)
    # Blank lines are tidied before the values go in, so that values arrive exactly as given.
    tidy = _BLANK_LINES.sub("\n\n", chosen).strip()
    return _SLOT.sub(lambda match: safe[match[1]], tidy)


def _contain(value: str, tags: set[str]) -> str:
    """Break closing tags that belong to the template: `</source>` becomes `<\\/source>`.

    Whatever a model might take for one counts, such as `</source >` or `</source end="1">`.
    """

    def broken(match: re.Match[str]) -> str:
        return match[0].replace("/", "\\/") if match[1].lower() in tags else match[0]

    return re.sub(r"<\s*/\s*(\w+)", broken, value)
