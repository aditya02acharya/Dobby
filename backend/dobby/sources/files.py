"""Files people supply, with the text read from them."""

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from dobby.contract import FileInfo
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.store.files import FileStore
from dobby.store.tables import FileRow, JobFileRow

from .extraction.extractor import Extractor
from .outline import write_outline


class Files:
    """Contents leave the disk within a day after the last row that names them is gone."""

    def __init__(self, store: FileStore, extractor: Extractor) -> None:
        self._store = store
        self._extractor = extractor

    async def intake(self, name: str, data: bytes, uploaded_by: str | None = None) -> FileInfo:
        """Store a file with its text. One that cannot be read is stored all the same.

        Its `note` then says why, and what to add instead.
        """
        if not data:
            raise Invalid(f"{name} is empty. Choose another file.")
        read = await self._extractor.extract(data, name=name)
        return await self._store.intake(
            name,
            data,
            uploaded_by,
            text=read.text if read.readable else None,
            outline=write_outline(read.outline),
            note=read.note,
            title=read.title,
            author=read.author,
            published_at=read.published_at,
            version=read.version,
        )

    async def delete(self, session: AsyncSession, file_id: str) -> None:
        """Raises `Conflict` while a job uses the file."""
        file = await session.get(FileRow, file_id, with_for_update=True)
        if file is None:
            raise NotFound("There is no such file.")
        used = await session.scalar(
            select(JobFileRow.job_id).where(JobFileRow.file_id == file_id).limit(1)
        )
        if used:
            raise Conflict(
                f"{file.name} belongs to a job. It is deleted together with the last job that "
                "uses it."
            )
        await session.delete(file)

    async def release(self, session: AsyncSession, job_id: str) -> int:
        """Call in the transaction that deletes a job, before deleting it.

        Removes the files that only this job uses, and returns how many there were.
        """
        # Nobody can start or stop using these files until the job is gone. Otherwise a new job
        # could lose a file it has just been given, or two last jobs each leave it to the other.
        await session.execute(
            select(FileRow.id)
            .join(JobFileRow, JobFileRow.file_id == FileRow.id)
            .where(JobFileRow.job_id == job_id)
            .order_by(FileRow.id)
            .with_for_update(of=FileRow)
        )
        other = aliased(JobFileRow)
        only_here = select(JobFileRow.file_id).where(
            JobFileRow.job_id == job_id,
            ~exists().where(other.file_id == JobFileRow.file_id, other.job_id != job_id),
        )
        removed = await session.scalars(
            delete(FileRow).where(FileRow.id.in_(only_here)).returning(FileRow.id)
        )
        return len(removed.all())
