"""Fetches what an agent made in its workspace and makes sure that it can be delivered."""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from dobby.core.errors import Invalid
from dobby.core.office import DECKS, WORD_FILES
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxFileMissing, SandboxRefused, SandboxUnavailable
from dobby.sandbox.models import CellValue
from dobby.sandbox.packing import fetch_folder
from dobby.sources.projects import LEFT_OUT

from .exports.formula_results import with_results, without_results
from .exports.markup import pictures, problems
from .exports.packages import TooMuchInside, read_package
from .exports.pictures import measure
from .formats import MARKDOWN, WORKBOOKS, ending

_FOLDERS = {
    **dict.fromkeys(WORD_FILES, "word/"),
    **dict.fromkeys(DECKS, "ppt/"),
    **dict.fromkeys(WORKBOOKS, "xl/"),
    ".zip": "",
}
_LARGEST_PICTURE = 20 * 1024 * 1024
# Made again by the tools that need them, and never what somebody asked for.
_CACHES = frozenset(
    {".git", "node_modules", "__pycache__", ".venv", "venv", ".pytest_cache", ".cache"}
)

_NO_FILE = ("not_found", "conflict")  # in the words of the sandbox: nothing there, or a folder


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

    async def collect(self, job_id: str, path: str, *, is_copy: bool = False) -> Collected:
        """A file as it is, a folder as a zip. In a changed copy of somebody's project the folders
        are left out that were left out when it was taken in, or they would count as changes."""
        path = path.strip().removeprefix("./").strip("/")
        name = PurePosixPath(path).name
        try:
            data = await self._sandbox.get(job_id, path) if path else None
        except SandboxRefused as problem:
            if problem.detail.get("reason") not in _NO_FILE:
                raise
            data = None
        if data is None:
            return Collected(await self._folder(job_id, path, is_copy), f"{name or 'files'}.zip")
        if not data:
            raise Invalid(f"{path} is empty. Write its content first, then register it again.")
        if ending(name) in WORKBOOKS:
            await asyncio.to_thread(_require_sound, name, data)
            data = await self._calculated(job_id, path, data)
        return Collected(data, name)

    async def _folder(self, job_id: str, path: str, is_copy: bool) -> bytes:
        try:
            return await fetch_folder(
                self._sandbox,
                job_id,
                path,
                leaving_out=_CACHES | LEFT_OUT if is_copy else _CACHES,
            )
        except SandboxFileMissing as problem:
            raise Invalid(
                f"There is no file or folder “{path or '.'}” in the workspace. Check the name, "
                "or make the file first."
            ) from problem

    async def _calculated(self, job_id: str, path: str, data: bytes) -> bytes:
        """Results beside the formulas that have none, so that every program shows them."""
        if not await asyncio.to_thread(without_results, data):
            return data
        try:
            answer = await self._sandbox.recalculate(job_id, path)
        except SandboxRefused, SandboxUnavailable:
            return data  # Office calculates them on opening; the check of formulas reports errors
        results: dict[str, CellValue] = {
            _unquoted(each.cell): each.error or each.after for each in answer.formulas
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


def _unquoted(address: str) -> str:
    """ "Five years!B4" for "'Five years'!B4", as a formula has to write it."""
    sheet, _, cell = address.rpartition("!")
    if sheet.startswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return f"{sheet}!{cell}"


def _require_sound(filename: str, data: bytes) -> None:
    """Refuse a file that is not what its name says, while its writer can still put it right."""
    suffix = ending(filename)
    if suffix == ".pdf":
        sound = b"%PDF-" in data[:1024]
    elif (folder := _FOLDERS.get(suffix)) is not None:
        try:
            sound = any(path.startswith(folder) for path in read_package(data))
        except TooMuchInside:
            raise
        except Invalid:
            sound = False
    else:
        return
    if not sound:
        raise Invalid(
            f"{filename} is not a {suffix[1:]} file, or it is damaged. Make it again with a "
            "program that writes this kind of file."
        )
