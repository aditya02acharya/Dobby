"""Looking at a finished page with the tool that its maker had, on the very bytes handed over.

The sandbox opens the page on a desktop and a phone, tries its values, prints its sheets, and says
what has to be mended. It reads no word of a model, so what it found counts.
"""

import asyncio
import io
import math
import re
import secrets
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from PIL import Image

from dobby.core.errors import DobbyError
from dobby.sandbox.client import Sandbox

_NAME = "page"
_COMMAND = ("python", "-m", "dobby_check.pages", f"{_NAME}.html")
_LONGEST_S = 300.0  # one of the shelf takes two to four seconds; many fields, or a busy computer
_LONGEST_LINE = 400  # characters; a fault can quote the page
_LINE = re.compile(r"^(MEND|LOOK AT|PRINTED): ", re.MULTILINE)
_PRINTED = re.compile(r"(\d+) sheets? of (\d+) by (\d+) mm$")
# The most telling first: a reviewer is not shown any number of them.
_WIDE = "on a wide screen, as it opens"
_PICTURES = {
    _WIDE: f"{_NAME}-1440.png",
    "on a phone, as it opens": f"{_NAME}-390.png",
    "on a wide screen, after its values were changed": f"{_NAME}-1440-changed.png",
    "on a phone, after its values were changed": f"{_NAME}-390-changed.png",
}
_HIGHEST = 1_600  # pixels of one picture; models make larger ones smaller, and nobody reads them
_MOST_PARTS = 2  # of a long page
_SHEET = re.compile(rf"{_NAME}-print-0*(\d+)\.png")


class NotLookedAt(DobbyError):
    """Nothing is known against the page."""

    code = "not_looked_at"


@dataclass(frozen=True)
class Sheets:
    """What comes out of a printer."""

    count: int
    wide: int  # millimetres
    high: int


@dataclass(frozen=True)
class PageLook:
    mend: tuple[str, ...] = ()  # faults
    look_at: tuple[str, ...] = ()  # what only somebody who knows the purpose can decide
    sheets: Sheets | None = None  # None: it is not meant for paper
    pictures: tuple[tuple[str, bytes], ...] = ()  # what each shows, and the PNG
    printed: tuple[bytes, ...] = ()  # each sheet


async def look_at_page(sandbox: Sandbox, page: bytes) -> PageLook:
    """In a workspace of its own, which no program of the job can reach.

    Raises `NotLookedAt` when the tool gave no usable answer, and `Unavailable` when there is no
    sandbox. Neither says anything about the page.
    """
    space = f"page-{secrets.token_hex(8)}"
    try:
        await sandbox.put(space, f"{_NAME}.html", page)
        done = await sandbox.exec(space, _COMMAND, timeout=_LONGEST_S)
        said = _said(done.stdout)
        faults = [words for kind, words in said if kind == "MEND"]
        if done.timed_out or done.exit_code != int(bool(faults)) or not said:
            why = "took too long" if done.timed_out else "gave no answer"
            raise NotLookedAt(f"The tool that opens and tries a page {why}.")
        left = [each.path for each in done.changed_files]
        printed = [await sandbox.get(space, name) for name in _sheets_in(left)]
        seen = {
            shows: await sandbox.get(space, name)
            for shows, name in _PICTURES.items()
            if name in left
        }
    finally:
        await sandbox.discard(space)
    pictures = await asyncio.to_thread(_in_order, seen, printed)
    remarks = [words for kind, words in said if kind == "LOOK AT"]
    return PageLook(
        mend=tuple(faults),
        # Not the list of the pictures, which is empty when none could be taken.
        look_at=tuple(each for each in remarks if each and not each.startswith(f"{_NAME}-")),
        sheets=next((_sheets(words) for kind, words in said if kind == "PRINTED"), None),
        pictures=tuple(pictures),
        printed=tuple(printed),
    )


def _said(output: str) -> list[tuple[str, str]]:
    """Each line with its kind. What a page wrote into one may run on over several."""
    starts = [*_LINE.finditer(output)]
    ends = [*(each.start() for each in starts[1:]), len(output)]
    return [
        (each[1], " ".join(output[each.end() : end].split())[:_LONGEST_LINE])
        for each, end in zip(starts, ends, strict=False)  # no end without a start
    ]


def _sheets_in(names: Collection[str]) -> list[str]:
    numbered = {int(found[1]): name for name in names if (found := _SHEET.fullmatch(name))}
    return [numbered[number] for number in sorted(numbered)]


def _in_order(seen: Mapping[str, bytes], printed: Sequence[bytes]) -> list[tuple[str, bytes]]:
    """Whoever prints a sheet never sees its phone, so its sheets come second."""
    parts = {shows: _parts(shows, picture) for shows, picture in seen.items()}
    sheets = [(f"sheet {n} as it is printed", each) for n, each in enumerate(printed, start=1)]
    rest = [each for shows, several in parts.items() if shows != _WIDE for each in several]
    return [*parts.get(_WIDE, []), *sheets, *rest]


def _parts(shows: str, picture: bytes) -> list[tuple[str, bytes]]:
    """A long page in pieces that can be read. None of one so wide that it is no picture."""
    try:
        whole = Image.open(io.BytesIO(picture), formats=["PNG"])
    except Image.DecompressionBombError:
        return []
    with whole:
        if whole.height <= _HIGHEST:
            return [(shows, picture)]
        pieces = []
        for number in range(min(_MOST_PARTS, math.ceil(whole.height / _HIGHEST))):
            top = number * _HIGHEST
            piece, out = (0, top, whole.width, min(top + _HIGHEST, whole.height)), io.BytesIO()
            whole.crop(piece).save(out, "PNG")
            pieces.append((f"{shows}, part {number + 1} from the top", out.getvalue()))
    return pieces


def _sheets(words: str) -> Sheets | None:
    found = _PRINTED.search(words)
    return Sheets(*map(int, found.groups())) if found else None
