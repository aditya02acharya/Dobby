"""How much of the material was read, counted from the records of what a model was really sent.

`material_parts` has one row for each piece of text or page that was in a message to a model. What
only a program opened is said apart: it proves that the bytes were used, not that anybody read them.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Coverage
from dobby.store.tables import MaterialPartRow, SourceRow

from .material_rows import Item
from .outline import numbered, read_outline
from .programs import read_by_programs

SHOWN, LOOKED, BY_PROGRAM = "shown", "looked", "program"  # `MaterialPartRow.how`

_MOST_RANGES = 3  # named one by one
_GAP = 2  # characters: the empty line after a page
_TABLES = frozenset({"row", "table"})  # what programs read, and nobody line by line

type Range = tuple[int, int]


@dataclass(frozen=True)
class Reading:
    """Of one item. `unread` says in words what no model was shown, or is empty."""

    coverage: Coverage
    unread: str = ""

    @property
    def is_complete(self) -> bool:
        return not self.unread


@dataclass
class _Seen:
    """What the records say about one file."""

    shown: dict[str, list[Range]] = field(default_factory=lambda: defaultdict(list))  # by member
    looked: set[int] = field(default_factory=set)  # pages
    by_program: bool = False


async def readings(session: AsyncSession, job_id: str, items: Sequence[Item]) -> dict[str, Reading]:
    """By the letter of each item."""
    seen = await _seen(session, job_id)
    sizes = await _sizes(session, job_id)

    def reading(item: Item) -> Reading:
        return _reading(item, seen[item.file.id], sizes.get(item.file.id, {}))

    found = {item.letter: reading(item) for item in items}
    # What was read whole needs no program, and looking through all of them takes a while.
    half_read = [item for item in items if not found[item.letter].is_complete]
    opened = await read_by_programs(session, job_id, half_read)
    for item in half_read:
        if item.file.id in opened:
            seen[item.file.id].by_program = True
            found[item.letter] = reading(item)
    return found


async def _sizes(session: AsyncSession, job_id: str) -> dict[str, dict[str, int]]:
    """Characters of the text of each file that is a source, by its path inside a project."""
    rows = await session.execute(
        select(SourceRow.file_id, SourceRow.member, func.max(SourceRow.size_chars))
        .where(SourceRow.job_id == job_id, SourceRow.file_id.is_not(None))
        .group_by(SourceRow.file_id, SourceRow.member)
    )
    sizes: dict[str, dict[str, int]] = defaultdict(dict)
    for file_id, member, size in rows:
        if file_id:
            sizes[file_id][member] = size
    return sizes


async def _seen(session: AsyncSession, job_id: str) -> Mapping[str, _Seen]:
    row = MaterialPartRow
    ranges = func.json_agg(
        aggregate_order_by(func.json_build_array(row.start, row.end), row.start, row.end)
    )
    found: dict[str, _Seen] = defaultdict(_Seen)
    for file_id, member, how, pieces in await session.execute(
        select(row.file_id, row.member, row.how, ranges)
        .where(row.job_id == job_id)
        .group_by(row.file_id, row.member, row.how)
    ):
        seen = found[file_id]
        if how == SHOWN:
            seen.shown[member] = _merged((start, end) for start, end in pieces)
        elif how == LOOKED:
            seen.looked |= {n for start, end in pieces for n in range(start, end + 1)}
        else:
            seen.by_program = True
    return found


def _reading(item: Item, seen: _Seen, sizes: Mapping[str, int]) -> Reading:
    if item.is_archive:
        return _of_project(item, seen, sizes)
    size = sizes.get("", 0)
    pages = numbered(read_outline(item.file.outline), size)
    if pages or (seen.looked and not seen.shown.get("")):
        return _of_pages(item, seen, pages)
    return _of_text(item, seen, size)


def _of_project(item: Item, seen: _Seen, sizes: Mapping[str, int]) -> Reading:
    """A file counts when all of it was shown."""
    total, begun = item.receipt.total, [member for member in seen.shown if member]
    if not begun:
        return _nothing(item, seen, total)
    read = sum(member in sizes and _holds(seen.shown[member], 0, sizes[member]) for member in begun)
    if total and read >= total:
        return Reading(_covered(seen, f"All {total:,} files", read, total))
    of = f" of {total:,}" if total else ""
    words = f"{read:,}{of} {'file' if read == 1 and not total else 'files'}"
    if in_part := len(begun) - read:
        words += f", and part of {in_part:,} more"
        if not read:
            words = f"Part of {_files(in_part)}{f' out of {total:,}' if total else ''}"
    left = f"{_files(total - read)} of {item.letter}"
    unread = left if total else f"The rest of {item.letter}"
    return Reading(_covered(seen, words, read, total), unread)


def _files(number: int) -> str:
    return f"{number:,} {'file' if number == 1 else 'files'}"


def _of_pages(item: Item, seen: _Seen, pages: Mapping[int, Range]) -> Reading:
    """A page without any text counts once somebody has looked at it."""
    noun = "slide" if item.receipt.unit == "slide" else "page"
    known = item.receipt.total or len(pages) or int(item.file.media_type.startswith("image/"))
    total = max(known, *seen.looked, *pages)
    shown = seen.shown.get("", [])
    read = seen.looked | {
        n for n, (a, b) in pages.items() if b > a and _holds(shown, a, max(a + 1, b - _GAP))
    }
    if not read:
        if shown:
            first = max((n for n, (a, _) in pages.items() if a <= shown[0][0]), default=min(pages))
            words = f"Part of {noun} {first}"
            coverage = _covered(seen, words, 0, total)
            return Reading(coverage, f"Most of {item.letter}")
        return _nothing(item, seen, total)
    # What has no text and was not said to be missing is a blank page.
    blank = {n for n, (a, b) in pages.items() if a == b} if not _is_partly_read(item) else set()
    left = set(range(1, total + 1)) - read - blank
    if known and not left:
        every = f"All {total:,} {noun}s" if total > 1 else "All of it"
        return Reading(_covered(seen, every, total, total))
    if not known:
        words = _named(noun, read, total)
        return Reading(_covered(seen, words, len(read), 0), f"The rest of {item.letter}")
    words = f"{_named(noun, read, total)} of {total:,}"
    if len(_runs(read)) > _MOST_RANGES:
        words = f"{len(read):,} of {total:,} {noun}s"
    unread = f"{_named(noun, left, total)} of {item.letter}"
    return Reading(_covered(seen, words, len(read), total), unread)


def _of_text(item: Item, seen: _Seen, size: int) -> Reading:
    """Lines are not counted one by one: the records have characters, and a share is honest."""
    total, unit = item.receipt.total, item.receipt.unit
    shown = seen.shown.get("", [])
    characters = sum(end - start for start, end in shown)
    if not characters or not size:
        return _nothing(item, seen, total)
    if _holds(shown, 0, size):
        if unit == "table":  # a database, whose text says what is in it and not the rows
            words = "The names of its tables and columns"
            unread = "" if seen.by_program else f"The rows of {item.letter}"
            return Reading(_covered(seen, words, 0, total), unread)
        whole = f"All {total:,} {unit}s" if total > 1 and unit else "All of it"
        if not _is_partly_read(item):
            return Reading(_covered(seen, whole, total, total))
        coverage = _covered(seen, "All that Dobby could read", 0, total)
        return Reading(coverage, f"What could not be read of {item.letter}")
    if seen.by_program and unit in _TABLES:  # a look at the first rows makes that no worse
        return _nothing(item, seen, total)
    share = min(characters / size, 0.99)
    read = round(total * share)
    words = f"About {max(share, 0.01):.0%} of it"
    if total > 1 and unit and not _is_partly_read(item):
        words = f"About {max(read, 1):,} of {total:,} {unit}s"
    coverage = _covered(seen, words, read, total)
    return Reading(coverage, f"About {1 - share:.0%} of {item.letter}")


def _nothing(item: Item, seen: _Seen, total: int) -> Reading:
    """Nobody reads two million rows. A program that used them all is what such a file is for."""
    unread = "" if seen.by_program and item.receipt.unit in _TABLES else item.letter
    return Reading(Coverage(of=total, by_program=seen.by_program), unread)


def _covered(seen: _Seen, words: str, shown: int, of: int) -> Coverage:
    return Coverage(words=words, shown=shown, of=of, by_program=seen.by_program)


def _is_partly_read(item: Item) -> bool:
    """A formula without a result was read: it is all that the cell holds."""
    return any(each.act != "calculate" for each in item.receipt.missing)


# --- ranges ---------------------------------------------------------------------------------------


def _merged(pieces: Iterable[Range]) -> list[Range]:
    merged: list[Range] = []
    for start, end in sorted(pieces):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        elif end > start:
            merged.append((start, end))
    return merged


def _holds(merged: Sequence[Range], start: int, end: int) -> bool:
    return any(a <= start and end <= b for a, b in merged)


def _runs(numbers: Iterable[int]) -> list[Range]:
    runs: list[Range] = []
    for number in sorted(numbers):
        if runs and number == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], number)
        else:
            runs.append((number, number))
    return runs


def _named(noun: str, numbers: set[int], total: int) -> str:
    """ "Pages 1 to 39 and 56 to 312"."""
    runs = _runs(numbers)
    if len(runs) > _MOST_RANGES:
        return f"{len(numbers):,} of the {total:,} {noun}s"
    named = [str(a) if a == b else f"{a} to {b}" for a, b in runs]
    listed = " and ".join(filter(None, [", ".join(named[:-1]), named[-1]]))
    return f"{noun.capitalize()}{'' if len(numbers) == 1 else 's'} {listed}"
