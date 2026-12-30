"""Keeping the files people supply."""

import mimetypes
from collections.abc import Sequence
from datetime import datetime
from pathlib import PurePath
from typing import Any

from dobby.contract import FileInfo
from dobby.core.clock import Clock
from dobby.core.errors import Invalid

from .blobs import Blobs
from .session import Database
from .tables import FileRow

_LONGEST_NAME = 200  # bytes; most file systems allow 255


class FileStore:
    """Stores a file with whatever text was read from it. It does not read files itself."""

    def __init__(self, database: Database, blobs: Blobs, clock: Clock) -> None:
        self._database = database
        self._blobs = blobs
        self._clock = clock

    async def intake(
        self,
        name: str,
        data: bytes,
        uploaded_by: str | None = None,
        *,
        text: str | None = None,
        outline: Sequence[dict[str, Any]] = (),
        note: str = "",
        title: str = "",
        author: str = "",
        published_at: datetime | None = None,
        version: str = "",
    ) -> FileInfo:
        """`uploaded_by` is a person's id. `outline` says where pages and tables start in `text`.

        The last four are what the file says about itself. `note` is about its text.
        """
        name = _plain_name(name)
        if not data:
            raise Invalid(f"{name} is empty. Choose another file.")
        row = FileRow(
            name=name,
            media_type=_media_type(name),
            size_bytes=len(data),
            sha256=await self._blobs.put(data),
            text_sha256=None if text is None else await self._blobs.put_text(text),
            outline=list(outline),
            readable=text is not None,
            note=note,
            title=title,
            author=author,
            published_at=published_at,
            version=version,
            uploaded_by_id=uploaded_by,
            uploaded_at=self._clock.now(),
        )
        async with self._database.session() as session:
            session.add(row)
        return FileInfo.model_validate(row)


def _plain_name(name: str) -> str:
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
    kind, compression = mimetypes.guess_file_type(name)
    if compression:  # `kind` is about what is inside
        return "application/gzip" if compression == "gzip" else "application/octet-stream"
    return kind or "application/octet-stream"
