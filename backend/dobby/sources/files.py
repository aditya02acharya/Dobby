"""Files people supply, with the text read from them."""

from collections.abc import AsyncIterable

from sqlalchemy import delete, exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from dobby.contract import FileInfo, FileOrigin, Missing, Peek
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.store.blobs import Blobs
from dobby.store.files import FileStore, plain_name
from dobby.store.tables import FileRow, JobFileRow

from .extraction.document import Extracted
from .extraction.extractor import Extractor
from .extraction.words import beginning
from .outline import write_outline

_UPLOADED = FileOrigin()
_DEEPEST = 3  # a message in a message in a message


class Files:
    """Contents leave the disk within a day after the last row that names them is gone."""

    def __init__(self, store: FileStore, blobs: Blobs, extractor: Extractor) -> None:
        self._store = store
        self._blobs = blobs
        self._extractor = extractor

    async def intake(
        self,
        name: str,
        data: bytes,
        uploaded_by: str | None = None,
        *,
        origin: FileOrigin = _UPLOADED,
    ) -> FileInfo:
        """The same as `receive`, for a file that is in memory already."""
        return await self._keep(name, await self._blobs.put(data), len(data), uploaded_by, origin)

    async def receive(
        self,
        name: str,
        chunks: AsyncIterable[bytes],
        uploaded_by: str | None = None,
        *,
        origin: FileOrigin = _UPLOADED,
    ) -> FileInfo:
        """Store a file with its text. One that cannot be read is stored all the same, and its
        receipt then says why. Raises `Invalid` for one that must not be kept."""
        sha, size = await self._blobs.receive(chunks)
        return await self._keep(name, sha, size, uploaded_by, origin)

    async def take_over(
        self,
        name: str,
        sha256: str,
        uploaded_by: str,
        origin: FileOrigin,
        *,
        private: bool,
        untrusted: bool,
    ) -> FileInfo:
        """Contents that are stored here already, such as a result that work goes on from."""
        size = self._blobs.path(sha256).stat().st_size
        return await self._keep(
            name, sha256, size, uploaded_by, origin, private=private, untrusted=untrusted
        )

    async def _keep(
        self,
        name: str,
        sha256: str,
        size: int,
        uploaded_by: str | None,
        origin: FileOrigin,
        *,
        private: bool = True,
        untrusted: bool = True,
        depth: int = 1,
    ) -> FileInfo:
        if not size:
            raise Invalid(f"{name} is empty. Choose another file.")
        read = await self._extractor.extract_stored(self._blobs.path(sha256), plain_name(name))
        if read.refused:
            raise Invalid(read.note)
        with_it, left_out = await self._attached(read, uploaded_by, origin, depth)
        if left_out:
            missing = [*read.receipt.missing, *left_out]
            receipt = read.receipt.model_copy(update={"missing": missing})
            read = read.model_copy(update={"receipt": receipt})
        kept = await self._store.keep(
            name,
            sha256,
            size,
            uploaded_by,
            text=read.text if read.readable else None,
            outline=write_outline(read.outline),
            note=read.note,
            title=read.title,
            author=read.author,
            published_at=read.published_at,
            version=read.version,
            receipt=read.receipt,
            origin=origin,
            private=private,
            untrusted=untrusted,
        )
        return kept.model_copy(update={"with_it": with_it})

    async def _attached(
        self, message: Extracted, uploaded_by: str | None, origin: FileOrigin, depth: int
    ) -> tuple[list[FileInfo], list[Missing]]:
        """The files that came with a message, each a file of its own, with those within them; and
        what is to be said about those that were not taken."""
        if message.attachments and depth == _DEEPEST:
            return [], [Missing(text="Its attachments were not taken out.")]
        found: list[FileInfo] = []
        left_out = []
        for each in message.attachments:
            sha = await self._blobs.put(each.data)
            size = len(each.data)
            try:
                file = await self._keep(each.name, sha, size, uploaded_by, origin, depth=depth + 1)
            except Invalid as refusal:
                left_out.append(Missing(text=f"{each.name} was left out. {refusal.message}"))
                continue
            found += [file.model_copy(update={"with_it": []}), *file.with_it]
        return found, left_out

    async def peek(self, file: FileRow) -> Peek:
        """Its beginning, for a person who opens the row."""
        peek = await self._extractor.peek(self._blobs.path(file.sha256), file.name)
        if peek.kind in ("text", "pages") and not peek.text and file.text_sha256:
            text, more = beginning(await self._blobs.get_text(file.text_sha256))
            return peek.model_copy(update={"text": text, "more": more})
        return peek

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
