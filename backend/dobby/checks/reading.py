"""Which supplied files were opened, from the record of what was shown and what programs did."""

from collections.abc import Iterable, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.sources.material_rows import Item
from dobby.sources.programs import read_by_programs
from dobby.store.tables import SourceRow

from .history import Part


async def opened_files(
    session: AsyncSession,
    job_id: str,
    items: Sequence[Item],
    sources: Iterable[SourceRow],
    parts: Iterable[Part],
) -> frozenset[str]:
    """Ids of files that became a source, that a model was shown, or that a program read."""
    opened = {source.file_id for source in sources if source.file_id}
    opened |= {part.file_id for part in parts}
    left = [item for item in items if item.file.id not in opened]
    return frozenset(opened | await read_by_programs(session, job_id, left))
