"""What a reviewer is given of a file: its words, its pages as pictures, or both.

That follows from the file and not from what it was called: a drawing that was registered as an
analysis has no words to judge it by, and a reviewer that was given nothing could only invent some.
"""

import base64
from collections.abc import Sequence
from dataclasses import dataclass

from dobby.contract import DeliverableKind
from dobby.core.errors import DobbyError
from dobby.deliverables.formats import MARKDOWN, PICTURES, TABLES, WEB_PAGES, WITH_PAGES
from dobby.store.tables import DeliverableRow

from .context import CannotCheck, CheckContext
from .headings import PUT_IN, of_picture
from .material import described, shown_text
from .nature import kinds_of
from .opening import suffix
from .visits import look_at

MOST_PICTURES = 8  # in one question
_FEW = 200  # letters and digits, about 40 words; fewer do not say what a file with pages shows
_ALL_WORDS = MARKDOWN | TABLES.keys()
_LOOKED_AT = frozenset({DeliverableKind.SLIDES, DeliverableKind.DESIGN})


@dataclass(frozen=True)
class Picture:
    """`deliverable_id` is empty when it is none of the work, such as a picture they gave."""

    url: str
    deliverable_id: str = ""
    filename: str = ""
    page: int = 0
    shows: str = ""  # what it is of a web page, which has no numbered ones


@dataclass(frozen=True)
class View:
    text: str
    pictures: tuple[Picture, ...] = ()
    may_do_without: bool = True  # the words alone are enough to judge by
    unseen: tuple[str, ...] = ()  # titles of files that should have been looked at


def named(text: str, pictures: Sequence[Picture]) -> str:
    """The text with a line for each picture, so that the reviewer can say which one it means."""
    lines = [
        of_picture(n, each.page, each.filename, each.shows)
        for n, each in enumerate(pictures, start=1)
    ]
    return "\n".join([text, *lines])


async def view_of(
    ctx: CheckContext, deliverables: Sequence[DeliverableRow], *, look: bool = False
) -> View:
    """`look`: how it looks is judged too, where that is a part of the work.

    Raises `CannotCheck` when there is neither a word nor a picture to judge by.
    """
    text = await shown_text(ctx, deliverables)
    chosen = [each for each in deliverables if ctx.records.version(each)]
    letters = {each.id: await _letters(ctx, each) for each in chosen}
    wanted = [each for each in chosen if _is_better_seen(ctx, each, letters[each.id], look=look)]
    may_do_without = any(letters.values()) and not (look and any(map(_is_all_looks, chosen)))
    pictures: list[Picture] = []
    missed: dict[str, DobbyError] = {}
    for each in wanted:
        if len(pictures) >= MOST_PICTURES:
            break
        try:
            pictures += await pictures_of(ctx, [each])
        except DobbyError as error:  # one that cannot be drawn hides none of the others
            missed[each.title] = error
    if missed and not pictures and not may_do_without:
        [error, *_] = missed.values()
        if isinstance(error, CannotCheck):
            raise unseen(wanted[0], error.message) from error
        raise error
    return View(text, tuple(pictures[:MOST_PICTURES]), may_do_without, tuple(missed))


async def _letters(ctx: CheckContext, deliverable: DeliverableRow) -> int:
    """Not its words: some scripts are written without spaces."""
    text = PUT_IN.sub("", await shown_text(ctx, [deliverable]))
    return sum(character.isalnum() for character in text)


def _is_all_looks(deliverable: DeliverableRow) -> bool:
    is_picture = suffix(deliverable.filename) in PICTURES
    return is_picture or deliverable.kind == DeliverableKind.DESIGN


def _is_better_seen(
    ctx: CheckContext, deliverable: DeliverableRow, letters: int, *, look: bool
) -> bool:
    if not letters or suffix(deliverable.filename) in PICTURES:
        return True
    if ctx.records.is_page(deliverable):
        return look  # its code says what it does, and the pictures how it looks
    if look and kinds_of(deliverable.kind, deliverable.filename) & _LOOKED_AT:
        return True
    # Whoever reads a text file has seen all of it.
    return letters < _FEW and suffix(deliverable.filename) in WITH_PAGES - _ALL_WORDS


async def pictures_of(ctx: CheckContext, deliverables: Sequence[DeliverableRow]) -> list[Picture]:
    found: list[Picture] = []
    for each in deliverables:
        if len(found) >= MOST_PICTURES or not ctx.records.version(each):
            continue
        if ctx.records.is_page(each) and suffix(each.filename) in WEB_PAGES:
            look = await look_at(ctx, each)
            found += [
                Picture(_as_url(image), each.id, each.filename, shows=shows)
                for shows, image in look.pictures
            ]
        else:
            found += [
                Picture(_as_url(image), each.id, each.filename, page)
                for page, image in enumerate(await ctx.pages(each), start=1)
            ]
    return found[:MOST_PICTURES]


def _as_url(image: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(image).decode()}"


def not_seen(view: View) -> tuple[str, ...]:
    """For the person, who might look at what the reviewer could not."""
    return tuple(f"“{title}” could not be looked at when it was judged." for title in view.unseen)


def unseen(deliverable: DeliverableRow, why: str) -> CannotCheck:
    """Not a fault of the work, and nothing another try would change."""
    return CannotCheck(
        f"{described(deliverable)} can only be judged by looking at it. {why}".strip(),
        resolution="somebody has looked at it, or a model that can see has",
        plain=f"Dobby could not look at “{deliverable.title}”.",
        to_do="Look at it yourself, and accept it if it is right.",
    )
