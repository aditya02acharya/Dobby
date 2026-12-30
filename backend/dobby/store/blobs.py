"""File contents, stored once each and named by their SHA-256."""

import asyncio
import hashlib
import os
import re
import secrets
from collections.abc import AsyncIterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from dobby.core.canonical import sha256
from dobby.core.errors import NotFound, Unavailable

_NAME = re.compile(r"[0-9a-f]{64}")
_FOLDERS = "[0-9a-f][0-9a-f]"


class Blobs:
    """Safe for several processes at once: a file appears under its name whole or not at all."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._drafts = root / "drafts"
        self._identity = root / "installation"

    async def put(self, data: bytes) -> str:
        return await asyncio.to_thread(self._put, data)

    async def receive(self, chunks: AsyncIterable[bytes]) -> tuple[str, int]:
        """Store what arrives piece by piece, without holding it in memory. Returns its name and
        size. When the sender gives up, nothing of it stays."""
        self._drafts.mkdir(parents=True, exist_ok=True)
        draft = self._drafts / secrets.token_hex(16)
        name = hashlib.sha256()
        size = 0
        try:
            with draft.open("xb") as file:
                async for chunk in chunks:
                    name.update(chunk)
                    size += len(chunk)
                    await asyncio.to_thread(file.write, chunk)
                await asyncio.to_thread(_settle, file)
            target = self._path(name.hexdigest())
            if not _renew(target):
                target.parent.mkdir(exist_ok=True)
                draft.replace(target)
        finally:
            draft.unlink(missing_ok=True)
        return name.hexdigest(), size

    async def get(self, sha: str) -> bytes:
        return await asyncio.to_thread(self._get, sha)

    async def put_text(self, text: str) -> str:
        return await self.put(text.encode("utf-8", "replace"))

    async def get_text(self, sha: str) -> str:
        return (await self.get(sha)).decode("utf-8")

    def path(self, sha: str) -> Path:
        """Where the content lives, for streaming it to a browser."""
        file = self._path(sha)
        if not file.is_file():
            raise NotFound("The contents of that file are no longer stored.")
        return file

    def identity(self) -> str:
        """Of the installation whose files these are. Empty when they do not say."""
        try:
            return self._identity.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""

    def identify(self, identity: str) -> None:
        """It lies beside the files, so that whoever copies them copies it too."""
        self._write(self._identity, identity.encode())

    def is_empty(self) -> bool:
        return not any(True for folder in self._root.glob(_FOLDERS) for _ in folder.iterdir())

    def stored_before(self, moment: datetime) -> Iterator[str]:
        """Names of everything stored before `moment`."""
        for folder in self._root.glob(_FOLDERS):
            for file in folder.iterdir():
                if _written_before(file, moment):
                    yield file.name

    def delete_if_stored_before(self, sha: str, moment: datetime) -> None:
        file = self._path(sha)
        if _written_before(file, moment):
            file.unlink(missing_ok=True)

    def delete_drafts_before(self, moment: datetime) -> None:
        """Remove what a crash left half written."""
        for file in self._drafts.glob("*"):
            if _written_before(file, moment):
                file.unlink(missing_ok=True)

    def _path(self, sha: str) -> Path:
        if not _NAME.fullmatch(sha):
            raise NotFound("That file does not exist.")
        return self._root / sha[:2] / sha

    def _put(self, data: bytes) -> str:
        sha = sha256(data)
        target = self._path(sha)
        if _renew(target):
            return sha
        self._write(target, data)
        return sha

    def _write(self, target: Path, data: bytes) -> None:
        self._drafts.mkdir(parents=True, exist_ok=True)
        target.parent.mkdir(exist_ok=True)
        draft = self._drafts / secrets.token_hex(16)
        try:
            with draft.open("xb") as file:
                file.write(data)
                _settle(file)
            draft.replace(target)
        finally:
            draft.unlink(missing_ok=True)

    def _get(self, sha: str) -> bytes:
        try:
            data = self._path(sha).read_bytes()
        except FileNotFoundError as error:
            raise NotFound("The contents of that file are no longer stored.") from error
        if sha256(data) != sha:
            raise Unavailable(
                "A stored file is damaged and was not used. Restore the blobs volume from a backup."
            )
        return data


def _settle(file: BinaryIO) -> None:
    """On the disk, and not only on its way there."""
    file.flush()
    os.fsync(file.fileno())


def _renew(file: Path) -> bool:
    """Count an existing file as new again, so that a clean-up under way leaves it alone."""
    try:
        os.utime(file)  # not `Path.touch`, which would create an empty file in its place
    except FileNotFoundError:
        return False
    return True


def _written_before(file: Path, moment: datetime) -> bool:
    try:
        return datetime.fromtimestamp(file.stat().st_mtime, UTC) < moment
    except FileNotFoundError:
        return False  # another process removed it first
