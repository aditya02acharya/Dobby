"""The material of a job as tools, checks and the engine load it, and how an item is named."""

import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import MaterialUse, Receipt, UseOrigin
from dobby.store.tables import FileRow, JobFileRow

_SUPPLIED = "supplied/"  # the folder of the workspace in which programs find it
_PROJECT = ".zip"
MOST_RULES = 30  # of one file, that a result is held against


@dataclass(frozen=True)
class Item:
    row: JobFileRow
    file: FileRow
    receipt: Receipt

    @property
    def letter(self) -> str:
        return self.row.letter

    @property
    def name(self) -> str:
        """In this job, where no other item has it."""
        return self.row.path

    @property
    def use(self) -> MaterialUse:
        """What it is used for now. Only a person can make rules binding, on the page or in the
        words of the request, so a guess of `follow` counts as `facts` until then."""
        if self.row.use == MaterialUse.FOLLOW and self.row.use_origin != UseOrigin.CHOSEN:
            return MaterialUse.FACTS
        return self.row.use

    @property
    def is_archive(self) -> bool:
        return self.name.lower().endswith(_PROJECT)


def quotable_words(item: Item) -> str:
    """What is unusual about quoting it, for whoever reads a list. Empty when nothing is."""
    usual = item.row.use not in (MaterialUse.LOOK, MaterialUse.BACKGROUND)
    if item.row.quotable == usual:
        return ""
    return "may be quoted" if item.row.quotable else "not to be quoted"


async def items_of(
    session: AsyncSession, job_id: str, *, also_replaced: bool = False
) -> list[Item]:
    """In the order of their letters, without what a person took away."""
    query = (
        select(JobFileRow, FileRow)
        .join(FileRow, FileRow.id == JobFileRow.file_id)
        .where(JobFileRow.job_id == job_id, JobFileRow.removed_at.is_(None))
        .order_by(func.length(JobFileRow.letter), JobFileRow.letter.collate("C"))
    )
    if not also_replaced:
        query = query.where(JobFileRow.replaced_by.is_(None))
    return [
        Item(row, file, Receipt.model_validate(file.receipt))
        for row, file in await session.execute(query)
    ]


def named(items: Sequence[Item], wanted: str) -> tuple[Item, str] | None:
    """The item, and the path inside it when it is a project.

    "B", "b", "contract (2).docx", "supplied/contract (2).docx" and "B/src/app.py" all work.
    """
    name = wanted.strip().removeprefix("./")
    in_folder = name.removeprefix(_SUPPLIED)
    if in_folder == name:
        letter, _, member = name.partition("/")
        found = next((each for each in items if each.letter == letter.upper()), None)
        # "b/data.csv" is a file that a program made, unless B has files in it.
        if found and (found.is_archive or not member):
            return found, member
    top, slash, member = in_folder.partition("/")
    # "shop/app.py" is a program's own copy of what is in shop.zip. Ours is in supplied/shop.
    unpacked_here = slash and in_folder != name
    for each in items:
        if folded(top) == folded(each.name) and (each.is_archive or not member):
            return each, member
        if unpacked_here and each.is_archive and folded(top) == folded(unpacked(each.name)):
            return each, member
    return None


def folded(name: str) -> str:
    """Two names that are the same here look the same to a person, however they are written."""
    return unicodedata.normalize("NFC", name).casefold().strip()


def unpacked(path: str) -> str:
    """Where a project lies once it is unpacked. Any other file stays where it is."""
    folder = path[: -len(_PROJECT)]
    return folder if folder and path.lower().endswith(_PROJECT) else path


def next_letter(used: Sequence[str]) -> str:
    """The one after the highest that was ever used."""
    number = max(map(_number, used), default=0) + 1
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def _number(letter: str) -> int:
    number = 0
    for each in letter:
        number = number * 26 + ord(each) - ord("A") + 1
    return number
