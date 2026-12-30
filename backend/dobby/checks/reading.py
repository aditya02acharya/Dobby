"""Which supplied files were really opened, from the record of what tools did."""

import re
from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.store.tables import FileRow, SourceRow, ToolCallRow, ToolCallState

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


async def opened_files(
    session: AsyncSession, job_id: str, files: Sequence[FileRow], sources: Iterable[SourceRow]
) -> frozenset[str]:
    """Ids of files that became a source, or that a program which ran read by name or pattern."""
    opened = {source.file_id for source in sources if source.file_id}
    if all(file.id in opened for file in files):
        return frozenset(opened)
    programs = await session.scalars(
        select(ToolCallRow.arguments["code"].astext).where(
            ToolCallRow.job_id == job_id,
            ToolCallRow.tool == "run_code",
            ToolCallRow.state == ToolCallState.DONE,
        )
    )
    for code in filter(None, programs):
        opened |= {file.id for file in files if _reads(code, file.name)}
    return frozenset(opened)


def _reads(code: str, name: str) -> bool:
    if re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", code):
        return True
    if not _OPENS_LISTED.search(code):
        return False
    if "supplied" in code and _WHOLE_FOLDER.search(code):
        return True
    patterns = {(match[1] or match[2]).rpartition("/")[2] for match in _PATTERN.finditer(code)}
    return any(fnmatchcase(name, pattern) for pattern in patterns)
