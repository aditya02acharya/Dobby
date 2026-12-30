"""Which supplied files were opened, from the record of what tools did.

A file that became a source was opened: the tool that did it read the bytes. For programs the
record has only their text and how they ended, because the sandbox does not report which files a
program opened. So a program counts for a file only when it ended well, names the file where it
is used and not merely talked about, and reads something at all.
"""

import re
from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.sources.material_rows import Item
from dobby.store.tables import SourceRow, ToolCallRow, ToolCallState

_PATTERN = re.compile(
    r"[\"'/]([^\"'/\s]*\*[^\"'/\s]*)[\"']|\b(?:in|ls|cat|for)\b[^\n]*?([\w./-]*\*[\w.-]*)"
)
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
    r"pdftotext|unzip|python3?)\b|<\s*[\w./\"']"
)
# A line that only says the name, or opens the file to write it.
_ONLY_SAYS = re.compile(
    r"^\s*(?:print|echo|printf|logging\.\w+|log(?:ger)?\.\w+|raise|assert)\b"
    r"|\bopen\([^)\n]*,\s*[\"'][wax]|\.write(?:_text|_bytes)?\(|>\s*[\w./\"']"
)


async def opened_files(
    session: AsyncSession, job_id: str, items: Sequence[Item], sources: Iterable[SourceRow]
) -> frozenset[str]:
    """Ids of files that became a source, or that a program which ran read by name or pattern."""
    opened = {source.file_id for source in sources if source.file_id}
    if all(item.file.id in opened for item in items):
        return frozenset(opened)
    programs = await session.scalars(
        select(ToolCallRow.arguments["code"].astext).where(
            ToolCallRow.job_id == job_id,
            ToolCallRow.tool == "run_code",
            ToolCallRow.state == ToolCallState.DONE,
            # One that stopped on an error, such as a file it did not find, shows nothing.
            ToolCallRow.data["exit_code"].astext == "0",
        )
    )
    for code in filter(None, programs):
        opened |= {item.file.id for item in items if _reads(code, item.name)}
    return frozenset(opened)


def _reads(code: str, name: str) -> bool:
    code = _COMMENT.sub("", code)
    if not _READS.search(code):
        return False
    named = re.compile(rf"(?<![\w.-]){re.escape(name)}(?![\w-])")
    if any(named.search(line) and not _ONLY_SAYS.search(line) for line in code.splitlines()):
        return True
    if not _OPENS_LISTED.search(code):
        return False
    if "supplied" in code and _WHOLE_FOLDER.search(code):
        return True
    patterns = {(match[1] or match[2]).rpartition("/")[2] for match in _PATTERN.finditer(code)}
    return any(fnmatchcase(name, pattern) for pattern in patterns)
