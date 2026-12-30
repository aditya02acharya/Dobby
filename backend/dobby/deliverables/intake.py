"""Fetches what an agent made in its workspace and makes sure that it can be delivered."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from dobby.core.errors import Invalid
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxFileMissing, SandboxRefused, SandboxUnavailable
from dobby.sandbox.models import CellValue, FileList

from .exports.formula_results import with_results, without_results
from .exports.markup import pictures, problems
from .exports.packages import read_package, write_package
from .exports.pictures import measure
from .formats import MARKDOWN, WORKBOOKS, ending

_FOLDERS = {".docx": "word/", ".pptx": "ppt/", ".xlsx": "xl/", ".xlsm": "xl/", ".zip": ""}
_MOST_FILES = 2_000
_LARGEST_FOLDER = 100 * 1024 * 1024
_LARGEST_PICTURE = 20 * 1024 * 1024
# Made again by the tools that need them, and never what somebody asked for.
_LEFT_OUT = {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache", ".cache"}


@dataclass(frozen=True)
class Draft:
    """The content of a version that is about to be stored."""

    data: bytes
    pictures: Mapping[str, bytes] = field(default_factory=dict)  # by the name used in the text


@dataclass(frozen=True)
class Collected:
    data: bytes
    name: str  # of the file as it is delivered


class Intake:
    def __init__(self, sandbox: Sandbox) -> None:
        self._sandbox = sandbox

    async def collect(self, job_id: str, path: str) -> Collected:
        """A file as it is, a folder as a zip."""
        path = path.strip().removeprefix("./").strip("/")
        name = PurePosixPath(path).name
        listing = await self._sandbox.list(job_id)
        inside = f"{path}/" if path else ""
        if any(file.path.startswith(inside) for file in listing.files):
            data = await self._folder(job_id, path, inside, listing)
            return Collected(data, f"{name or 'files'}.zip")
        try:
            data = await self._sandbox.get(job_id, path or ".")
        except SandboxFileMissing as problem:
            raise Invalid(
                f"There is no file or folder “{path or '.'}” in the workspace. Check the name, "
                "or make the file first."
            ) from problem
        if not data:
            raise Invalid(f"{path} is empty. Write its content first, then register it again.")
        if ending(name) in WORKBOOKS:
            await asyncio.to_thread(_require_sound, name, data)
            data = await self._calculated(job_id, path, data)
        return Collected(data, name)

    async def _folder(self, job_id: str, path: str, prefix: str, listing: FileList) -> bytes:
        if listing.truncated:
            raise Invalid(
                "The workspace has too many files to deliver a folder from it for certain. Delete "
                "what is not needed, such as installed packages, or make a zip and register that."
            )
        found = [
            file
            for file in listing.files
            if file.path.startswith(prefix)
            and not _LEFT_OUT & set(PurePosixPath(file.path[len(prefix) :]).parts)
        ]
        if not found:
            raise Invalid(f"The folder “{path or '.'}” has no files that could be delivered.")
        if len(found) > _MOST_FILES or sum(file.size for file in found) > _LARGEST_FOLDER:
            raise Invalid(
                f"The folder “{path}” is too large to deliver: at most {_MOST_FILES} files and "
                f"{_LARGEST_FOLDER // 1024**2} MB. Leave out what the recipient does not need."
            )
        contents = {}
        for file in sorted(found, key=lambda each: each.path):
            contents[file.path[len(prefix) :]] = await self._sandbox.get(job_id, file.path)
        return await asyncio.to_thread(write_package, contents)

    async def _calculated(self, job_id: str, path: str, data: bytes) -> bytes:
        """Results beside the formulas that have none, so that every program shows them."""
        if not await asyncio.to_thread(without_results, data):
            return data
        try:
            answer = await self._sandbox.recalculate(job_id, path)
        except SandboxRefused, SandboxUnavailable:
            return data  # Office calculates them on opening; the check of formulas reports errors
        results: dict[str, CellValue] = {
            each.cell: each.error or each.after for each in answer.formulas
        }
        return await asyncio.to_thread(with_results, data, results)

    async def draft(
        self, job_id: str, filename: str, data: bytes, kept: Mapping[str, bytes]
    ) -> Draft:
        """For the agent's Markdown: refuse charts that cannot be drawn, and fetch its pictures.

        `kept` are the pictures of the version before, for when a file is no longer there.
        """
        if ending(filename) not in MARKDOWN:
            await asyncio.to_thread(_require_sound, filename, data)
            return Draft(data)
        text = data.decode("utf-8", "replace")
        if wrong := problems(text):
            raise Invalid(" ".join(wrong))
        fetched = {}
        for name in pictures(text):
            fetched[name] = await self._picture(job_id, name, kept.get(name))
        return Draft(data, fetched)

    async def _picture(self, job_id: str, name: str, kept: bytes | None) -> bytes:
        if "://" in name or name.startswith(("data:", "//")):
            raise Invalid(
                f"The picture {name[:100]} is on another server. Save it in the workspace and "
                "refer to it by its file name, so that it goes with the document."
            )
        try:
            data = await self._sandbox.get(job_id, name, max_bytes=_LARGEST_PICTURE)
        except (SandboxRefused, SandboxUnavailable) as problem:
            if kept is not None:
                return kept
            if isinstance(problem, SandboxUnavailable):
                raise
            raise Invalid(
                f"There is no picture “{name}” in the workspace. Make it with run_code, or write "
                "a ```chart block, which becomes a chart the recipient can edit."
            ) from problem
        if await asyncio.to_thread(measure, data) is None:
            raise Invalid(f"“{name}” is not a picture that documents can show. Save it as PNG.")
        return data


def _require_sound(filename: str, data: bytes) -> None:
    """Refuse a file that is not what its name says, while its writer can still put it right."""
    suffix = ending(filename)
    if suffix == ".pdf":
        sound = b"%PDF-" in data[:1024]
    elif (folder := _FOLDERS.get(suffix)) is not None:
        try:
            sound = any(path.startswith(folder) for path in read_package(data))
        except Invalid:
            sound = False
    else:
        return
    if not sound:
        raise Invalid(
            f"{filename} is not a {suffix[1:]} file, or it is damaged. Make it again with a "
            "program that writes this kind of file."
        )
