"""Where in the files a finding is, and which statements stand there. Worked out by code."""

import asyncio
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any
from zipfile import BadZipFile

from dobby.contract import DeliverableKind, Spot
from dobby.deliverables.formats import MARKDOWN, PICTURES, WEB_PAGES
from dobby.deliverables.words import as_text
from dobby.evidence.marks import Statement, statements, utf16_offsets
from dobby.store.tables import DeliverableRow, DeliverableVersionRow

from .context import CheckContext
from .opening import suffix
from .pointing import Places, Pointer, Shown, lines_between
from .project import Project
from .seeing import Picture

_LONGEST = 500  # characters of a `Spot`
_CELL = re.compile(r"(?P<cell>[^!\n]{1,40}![A-Z]{1,3}\d+)(?::\s.*)?", re.DOTALL)
_PAGE = re.compile(r"(?:page|slide)\s+(\d{1,4})", re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    spots: tuple[Spot, ...] = ()
    about: tuple[str, ...] = ()  # as in `CheckResult`


class ShownFile:
    """One version of a file: `shown` is the text that a person reads beside the findings, and
    `words` is what a model reads of it. Either can be empty. `code` has the texts that are shown
    with numbered lines, by their path in the archive, or "" for the file itself."""

    def __init__(
        self,
        id_: str,
        version: int,
        *,
        pages: int,
        shown: str,
        words: str,
        code: Mapping[str, str] | None = None,
    ) -> None:
        self.id = id_
        self.version = version
        self.pages = pages
        self.shown = shown
        self.words = words
        self.text = shown or words
        self._places = Places(self.text)
        self._code = code or {}

    @cached_property
    def _read(self) -> Shown:
        return Shown(self.words)

    @cached_property
    def _members(self) -> dict[str, Places]:
        return {path: Places(text) for path, text in self._code.items()}

    @cached_property
    def _statements(self) -> list[Statement]:
        return statements(self.shown)

    def claims_at(self, start: int, end: int) -> list[int]:
        """The numbers of the claims behind what stands there."""
        return [
            each.claim_number
            for each in self._statements
            if each.start < end and start < each.marker_end
        ]

    def find(self, words: str) -> tuple[Spot | None, tuple[int, int] | None]:
        """The place that these words name, and from where to where it is in `text`."""
        words = words.strip()
        if (cell := _CELL.fullmatch(words)) and f"{cell['cell']}: " in self.words:
            return self._spot(kind="cells", cells=cell["cell"]), None
        if (page := _PAGE.fullmatch(words)) and 1 <= int(page[1]) <= self.pages:
            return self._spot(kind="page", start=int(page[1])), None
        place = self._places.find(words)
        if self.shown and place:
            return self.between(*place), place
        for path, places in self._members.items():
            if path and (there := places.find(words)):
                at = {"path": path[:_LONGEST], "words": places.text[slice(*there)][:_LONGEST]}
                return self._spot(kind="lines", **at, **lines_between(places.text, *there)), None
        return (self._spot(words=words[:_LONGEST]) if self._read.has(words) else None), place

    def between(self, start: int, end: int) -> Spot:
        """Of `shown`."""
        utf16 = utf16_offsets(self.shown)
        place: dict[str, Any] = {
            "words": self.shown[start:end][:_LONGEST],
            "text_start": utf16(start),
            "text_end": utf16(end),
        }
        if "" in self._code:
            place |= {"kind": "lines", **lines_between(self.shown, start, end)}
        return self._spot(**place)

    def _spot(self, *, kind: str = "words", **place: Any) -> Spot:
        return Spot(kind=kind, deliverable_id=self.id, version=self.version, **place)


async def found_at(
    ctx: CheckContext, pointers: Sequence[Pointer], pictures: Sequence[Picture] = ()
) -> Found:
    """The places in the files under check, in the order given. What is in no file, such as the
    sentence above the work, has none."""
    spots: list[Spot] = []
    claims: dict[int, None] = {}
    seen = Shown("", [each.page for each in pictures])
    files = [
        await _shown(ctx, each) for each in ctx.subject.deliverables if ctx.records.version(each)
    ]
    for pointer in pointers:
        if number := seen.picture_of(pointer):
            if spot := _in_picture(ctx, pointer, pictures[number - 1]):
                spots.append(spot)
            continue
        for file in files:
            spot, numbers = await asyncio.to_thread(_in_file, file, pointer.words)
            if spot:
                spots.append(spot)
                claims |= dict.fromkeys(numbers)
                break
    return Found(tuple(spots), about_claims(claims))


async def of_claims(ctx: CheckContext, numbers: Collection[int]) -> tuple[Spot, ...]:
    """Where the file under check makes these statements."""
    file = await _shown(ctx, ctx.deliverable)
    return tuple(
        file.between(each.start, each.end)
        for each in await asyncio.to_thread(statements, file.shown)
        if each.claim_number in numbers
    )


def about_claims(numbers: Collection[int]) -> tuple[str, ...]:
    return tuple(f"claim:{number}" for number in numbers)


def _in_picture(ctx: CheckContext, pointer: Pointer, picture: Picture) -> Spot | None:
    file = next((e for e in ctx.records.deliverables if e.id == picture.deliverable_id), None)
    if file is None:
        return None
    part = pointer.part or pointer.words
    return Spot(
        kind="page" if picture.page else "file",
        start=picture.page or None,
        part=f"{picture.shows}: {part}" if picture.shows else part,
        deliverable_id=file.id,
        version=ctx.version_of(file).number,
    )


def _in_file(file: ShownFile, words: str) -> tuple[Spot | None, list[int]]:
    """The place, and the numbers of the claims that stand behind it."""
    spot, place = file.find(words)
    return spot, file.claims_at(*place) if place and file.shown else []


async def _shown(ctx: CheckContext, row: DeliverableRow) -> ShownFile:
    version, data, words = ctx.version_of(row), await ctx.data(row), await ctx.text(row)
    return await asyncio.to_thread(shown_file, version, row, data, words)


def shown_file(
    version: DeliverableVersionRow, row: DeliverableRow, data: bytes, words: str
) -> ShownFile:
    """What is shown as pages or as a picture has no text beside the findings."""
    shown = "" if suffix(row.filename) in PICTURES else as_text(data, row.filename) or ""
    return ShownFile(
        row.id,
        version.number,
        pages=len(version.pages),
        shown=shown,
        words=words,
        code=_code(row, data, shown),
    )


def _code(row: DeliverableRow, data: bytes, shown: str) -> dict[str, str]:
    ending = suffix(row.filename)
    if ending == ".zip":
        try:
            project = Project.read(row.filename, data)
        except ValueError, BadZipFile:
            return {}
        return {f"{project.folder}{path}": text for path, text in project.texts.items()}
    is_program = row.kind == DeliverableKind.SOFTWARE and ending not in MARKDOWN | {".txt"}
    return {"": shown} if shown and (ending in WEB_PAGES or is_program) else {}
