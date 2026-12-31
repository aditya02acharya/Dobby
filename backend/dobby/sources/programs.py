"""Which files of the material a program opened, from the text of the programs that ran.

The sandbox does not report which files a program opened. So one counts for a file only when it
ended well, names the file where it is used and not merely talked about, and reads something at all.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.store.tables import ToolCallRow, ToolCallState

from .material_rows import Item, unpacked

_QUOTED_PATTERN = re.compile(r"[\"'/]([^\"'/\s]*\*[^\"'/\s]*)[\"']")
_BARE_PATTERN = re.compile(r"(?<![\w./-])[\w./-]*\*[\w.-]*")
_SHELL_WORD = re.compile(r"\b(?:in|ls|cat|for)\b")  # before a pattern without quotes
_EVERYTHING = re.compile(r"\b(?:in|ls|cat)\s+\*(?=\s|;|$)")  # any other star alone multiplies
_WHOLE_FOLDER = re.compile(r"\b(?:listdir|iterdir|scandir|walk|rglob)\b")
# Something is opened whose name the program only learned from a listing. `open("out.txt", "w")`
# after a listing reads none of the files in it.
_OPENS_LISTED = re.compile(
    r"\bopen\(\s*(?![\"')])(?![^)\n]*[\"'][wax])|\.read_(?:text|bytes)\(|\.open\(\s*(?:\)|[\"']r)|"
    r"\b(?:read_\w+|load\w*|Document|Presentation|PdfReader|ZipFile)\(\s*(?![\"')])|"
    r"\b(?:cat|head|tail|sed|awk|grep|pdftotext)\b"
)

_COMMENT = re.compile(r"(?m)^\s*#.*$|\s#\s.*$")
# The program reads something, in Python or in a shell.
_READS = re.compile(
    r"\bopen\(|\.read\w*\(|\bread_\w+\(|\bload\w*\(|\b(?:Document|Presentation|PdfReader|"
    r"ZipFile|reader|DictReader|connect)\(|\b(?:cat|head|tail|sed|awk|grep|wc|sort|cut|jq|"
    r"pdftotext|unzip|python3?|pytest|node|npm)\b|<\s*[\w./\"']"
)
# A line that only says the name, or opens the file to write it.
_ONLY_SAYS = re.compile(
    r"^\s*(?:print|echo|printf|logging\.\w+|log(?:ger)?\.\w+|raise|assert)\b"
    r"(?!.*(?:\bopen\(|\bread_\w+\(|\.read_\w+\())"
    r"|\bopen\([^)\n]*,\s*[\"'][wax]|\.write(?:_text|_bytes)?\(|>\s*[\w./\"']"
)


async def read_by_programs(
    session: AsyncSession, job_id: str, items: Sequence[Item]
) -> frozenset[str]:
    """Ids of the files that a program read by name or pattern."""
    if not items:
        return frozenset()
    found = set[str]()
    for code, _ in await _that_ran(session, job_id):
        found |= {
            item.file.id
            for item in items
            if item.file.id not in found and any(reads(code, name) for name in _names(item))
        }
    return frozenset(found)


async def results_over(session: AsyncSession, job_id: str, item: Item) -> list[str]:
    """What the programs that read this file reported."""
    ran = await _that_ran(session, job_id)
    return [result for code, result in ran if any(reads(code, name) for name in _names(item))]


async def _that_ran(session: AsyncSession, job_id: str) -> list[tuple[str, str]]:
    """The programs that ended well, each with its result."""
    rows = await session.execute(
        select(ToolCallRow.arguments["code"].astext, ToolCallRow.result).where(
            ToolCallRow.job_id == job_id,
            ToolCallRow.tool == "run_code",
            ToolCallRow.state == ToolCallState.DONE,
            # One that stopped on an error, such as a file it did not find, shows nothing.
            ToolCallRow.data["exit_code"].astext == "0",
        )
    )
    return [(code, result) for code, result in rows if code]


def _names(item: Item) -> list[str]:
    """A project is a folder there, and its bare name could be any word of a program."""
    if not item.is_archive:
        return [item.name]
    return [f"{place}/{unpacked(item.name)}" for place in ("supplied", "work")]


def reads(code: str, name: str) -> bool:
    """Whether a program opens this file or something in this folder."""
    program = _read_through(code)
    return program is not None and program.opens(name)


@dataclass(frozen=True)
class _Program:
    """What is the same for every file it could have read, worked out once."""

    using: str  # its lines, without those that only say a name
    is_whole_folder: bool
    patterns: frozenset[str]

    def opens(self, name: str) -> bool:
        if self.is_whole_folder or any(fnmatchcase(name, each) for each in self.patterns):
            return True
        # The plain search is quick, and hundreds of files are looked for in every program.
        return name in self.using and bool(
            re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", self.using)
        )


@lru_cache(maxsize=256)
def _read_through(code: str) -> _Program | None:
    """None when it reads nothing."""
    code = _COMMENT.sub("", code)
    if not _READS.search(code):
        return None
    opens_listed = bool(_OPENS_LISTED.search(code))
    return _Program(
        "\n".join(line for line in code.splitlines() if not _ONLY_SAYS.search(line)),
        opens_listed and "supplied" in code and bool(_WHOLE_FOLDER.search(code)),
        frozenset(_patterns(code)) if opens_listed else frozenset(),
    )


def _patterns(code: str) -> Iterator[str]:
    for line in code.splitlines():
        if "*" not in line:
            continue
        found = [match[1] for match in _QUOTED_PATTERN.finditer(line)]
        if word := _SHELL_WORD.search(line):
            bare = [match[0] for match in _BARE_PATTERN.finditer(line, word.end())]
            found += [each for each in bare if each.strip("*")]
            found += ["*"] if _EVERYTHING.search(line) else []
        yield from (each.rpartition("/")[2] for each in found)
