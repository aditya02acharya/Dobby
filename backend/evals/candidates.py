"""Candidate wordings on disk. They look like the prompt files that ship, and are read like them."""

from hashlib import sha256
from pathlib import Path

from dobby.core.errors import Invalid
from dobby.prompts.files import PromptFile, parse, shipped


def version_of(body: str) -> str:
    """The same words always have the same version, so nothing is stored twice."""
    return f"c-{sha256(body.encode()).hexdigest()[:8]}"


def write(prompt: PromptFile, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{prompt.name}@{prompt.version}.md"
    head = (
        f"---\nname: {prompt.name}\nversion: {prompt.version}\npurpose: {prompt.purpose}\n"
        f"inputs: {', '.join(sorted(prompt.inputs))}\n---\n"
    )
    path.write_text(f"{head}{prompt.body}\n", encoding="utf-8")
    return path


def read(path: Path, name: str) -> PromptFile:
    """The words decide the version. One written by hand could name other words that are stored
    already, and those would be put in use instead of the ones that passed the gate."""
    try:
        found = parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as problem:
        raise Invalid(f"{path} cannot be read: {problem}") from problem
    if found.name != name:
        raise Invalid(f"{path} is a version of {found.name}, not of {name}.")
    return shipped()[name].with_body(found.body, version_of(found.body))
