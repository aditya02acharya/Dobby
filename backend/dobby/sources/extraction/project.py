"""A project in a zip: what is in it, and what it would need to run."""

from pathlib import PurePosixPath

from dobby.contract import Receipt
from dobby.sources.projects import Locked, Project, open_project, read_members

from .document import Extracted
from .kinds import Given
from .needed import missing_packages
from .words import count, joined
from .writer import TextFull, Writer, tidy

_LARGEST_READ = 1_000_000  # bytes of a file that may say what the project needs


def read_project(given: Given) -> Extracted:
    try:
        with given.open() as file:
            project = open_project(file)
            texts = {
                name: data.decode("utf-8", "replace")
                for name, data in read_members(file, most=_LARGEST_READ, wanted=_is_telling)
            }
    except Locked:
        return Extracted.unreadable("It has a password. Add a copy without one.", act="unlock")
    if not project.members:
        return Extracted.unreadable("There is no file in this zip.")
    return Extracted(
        text=_tree(project, given.until),
        receipt=Receipt(
            what=_what(project),
            unit="file",
            total=len(project.members),
            not_runnable=missing_packages(project, texts),
        ),
    )


def _is_telling(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return (
        name.endswith(".py")
        or name in {"pyproject.toml", "pipfile", "package.json"}
        or (name.startswith("requirements") and name.endswith((".txt", ".in")))
    )


def _what(project: Project) -> str:
    parts = [count(len(project.members), "file"), joined(project.languages[:3])]
    if project.left_out:
        names = [*project.left_out[:3]]
        parts.append(f"without {joined([*names, 'more'] if project.left_out[3:] else names)}")
    return ", ".join(filter(None, parts))


def _tree(project: Project, until: float) -> str:
    """The files with their sizes. What is in them is read one by one."""
    writer = Writer(until)
    try:
        writer.line(_what(project))
        if project.entry_points:
            writer.line(f"Probably started with: {', '.join(project.entry_points)}")
        writer.line("Has tests" if project.tests else "No tests were found")
        writer.line("")
        for member in project.members:
            writer.line(f"{tidy(member.path)}  {member.size_bytes:,} bytes")
    except TextFull:
        writer.section("cut")
    return writer.text
