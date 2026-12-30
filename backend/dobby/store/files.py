"""Keeping the files people supply."""

import mimetypes
from collections.abc import Sequence
from datetime import datetime
from pathlib import PurePath
from typing import Any

from dobby.contract import FileInfo, FileOrigin, Receipt
from dobby.core.clock import Clock

from .blobs import Blobs
from .session import Database
from .tables import FileRow

_LONGEST_NAME = 200  # bytes; most file systems allow 255
_MEDIA_TYPES = {  # that Python does not know, or takes for something else
    ".ipynb": "application/x-ipynb+json",
    ".rs": "text/x-rust",
    ".ts": "text/x-typescript",
    ".tsx": "text/x-typescript",
}


class FileStore:
    """Stores a file with whatever text was read from it. It does not read files itself."""

    def __init__(self, database: Database, blobs: Blobs, clock: Clock) -> None:
        self._database = database
        self._blobs = blobs
        self._clock = clock

    async def keep(
        self,
        name: str,
        sha256: str,
        size: int,
        uploaded_by: str | None = None,
        *,
        text: str | None = None,
        outline: Sequence[dict[str, Any]] = (),
        note: str = "",
        title: str = "",
        author: str = "",
        published_at: datetime | None = None,
        version: str = "",
        receipt: Receipt,
        origin: FileOrigin,
        private: bool = True,
        untrusted: bool = True,
    ) -> FileInfo:
        """A file whose contents are in `Blobs`. `uploaded_by` is a person's id. `outline` says
        where pages and tables start in `text`, and `note` is about that text.

        Title, author, date and version are what the file says about itself.
        """
        name = plain_name(name)
        row = FileRow(
            name=name,
            media_type=_media_type(name),
            size_bytes=size,
            sha256=sha256,
            text_sha256=None if text is None else await self._blobs.put_text(text),
            outline=list(outline),
            readable=text is not None,
            note=note,
            title=title,
            author=author,
            published_at=published_at,
            version=version,
            receipt=receipt.model_dump(mode="json"),
            origin=origin.model_dump(mode="json"),
            private=private,
            untrusted=untrusted,
            uploaded_by_id=uploaded_by,
            uploaded_at=self._clock.now(),
        )
        async with self._database.session() as session:
            session.add(row)
        return FileInfo.model_validate(row)


def plain_name(name: str) -> str:
    """The last part of a path, without characters that could disturb a header or a terminal."""
    last = PurePath(name.replace("\\", "/")).name
    plain = "".join(character for character in last if character.isprintable())
    if not plain.strip(". "):  # "..", which would lead out of a folder
        return "file"
    ending = PurePath(plain).suffix
    if len(ending.encode()) > _LONGEST_NAME // 2:
        ending = ""
    start = plain.removesuffix(ending).encode()[: _LONGEST_NAME - len(ending.encode())]
    return start.decode(errors="ignore") + ending


def _media_type(name: str) -> str:
    if known := _MEDIA_TYPES.get(PurePath(name).suffix.lower()):
        return known
    kind, compression = mimetypes.guess_file_type(name)
    if compression:  # `kind` is about what is inside
        return "application/gzip" if compression == "gzip" else "application/octet-stream"
    return kind or "application/octet-stream"
