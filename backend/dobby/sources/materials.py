"""What people hand over to a job: adding to it, and saying what each item is for."""

from collections.abc import Collection, Sequence
from pathlib import PurePosixPath

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    FINAL_STATUSES,
    Coverage,
    FileInfo,
    Material,
    MaterialChange,
    MaterialIn,
    MaterialUse,
    Person,
    Role,
    Rule,
    UseOrigin,
)
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.organisation.access import Authority, require_job
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import EvidenceRow, FileRow, JobFileRow, JobRow, SourceRow

from .coverage import readings
from .material_rows import Item, folded, items_of, next_letter, unpacked

_MOST = 500  # items in one job
_TOO_MANY = f"A job takes at most {_MOST} files. Put those that belong together in a zip."
_NOT_QUOTED = frozenset({MaterialUse.LOOK, MaterialUse.BACKGROUND})


class Materials:
    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock

    # --- Handing over -----------------------------------------------------------

    async def add(
        self,
        session: AsyncSession,
        job: JobRow,
        wanted: Sequence[MaterialIn],
        person: Person,
        *,
        command_id: str | None = None,
        vetted: Collection[str] = (),
    ) -> list[str]:
        """Add files in the caller's transaction, which holds the lock on `job`.

        Returns their letters, in order. A file that the job has already keeps its letter, and one
        that comes with a letter gets that one or nothing: the person's words mean it by it.
        `vetted`: as for `require_own`.
        """
        if not wanted:
            return []
        files = await require_own(session, person, [each.file_id for each in wanted], vetted)
        rows = list(await session.scalars(select(JobFileRow).where(JobFileRow.job_id == job.id)))
        now = self._clock.now()
        letters = []
        allowed = {each.file_id for each in wanted if each.show_secrets}
        spoken_for = [each.letter for each in wanted if each.letter]
        for each in wanted:
            row = next((row for row in rows if row.file_id == each.file_id), None)
            _require_free(each.letter, row, rows)
            if row is None:
                row = JobFileRow(
                    job_id=job.id,
                    file_id=each.file_id,
                    letter=each.letter or next_letter([*spoken_for, *(row.letter for row in rows)]),
                    path=_free_path(files[each.file_id].name, rows),
                    added_at=now,
                    command_id=command_id,
                )
                session.add(row)
                rows.append(row)
            row.removed_at = row.replaced_by = None
            row.group = each.group or row.group
            old = _replaced(rows, row, each.replaces)
            _settle(row, each, old)
            if old:
                old.replaced_by = row.letter
            if row.letter not in letters:
                letters.append(row.letter)
        if sum(row.removed_at is None for row in rows) > _MOST:
            raise Invalid(_TOO_MANY)
        job.updated_at = now
        data = {"letters": letters, "command_id": command_id}
        if shown := [row.letter for row in rows if row.file_id in allowed]:
            data["secrets_shown"] = shown
        await self._events.append(session, job.id, "material.added", data, person.name)
        return letters

    async def add_to_job(
        self, job_id: str, wanted: Sequence[MaterialIn], person: Person
    ) -> list[Material]:
        """The same for a job under way, without any instruction. Returns what was added."""
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            if job.status in FINAL_STATUSES:
                raise Conflict("This job has ended. Add it with a revision.")
            letters = await self.add(session, job, wanted, person)
            await session.flush()
            items = await items_of(session, job_id)
            read = await readings(session, job_id, items)
            return [
                _as_material(item, read[item.letter].coverage)
                for item in items
                if item.letter in letters
            ]

    # --- What it is for ---------------------------------------------------------

    async def change(
        self, job_id: str, letter: str, wanted: MaterialChange, person: Person
    ) -> Material:
        async with self._database.session() as session:
            job = await require_job(session, person, job_id, Authority.CHANGE, lock=True)
            if job.status in FINAL_STATUSES:
                raise Conflict("This job has ended. Send a revision, then change its material.")
            items = await items_of(session, job_id, also_replaced=True)
            item = next((each for each in items if each.letter == letter.upper()), None)
            if item is None:
                raise NotFound(f"This job has no material {letter[:10]}. Reload the job.")
            if wanted.removed:
                await _require_uncited(session, item)
            if fields := _change(item.row, wanted):
                if wanted.removed:
                    item.row.removed_at = self._clock.now()
                    for each in items:  # it counts again, unless something else has its place
                        if each.row.replaced_by == item.letter:
                            each.row.replaced_by = item.row.replaced_by
                job.updated_at = self._clock.now()
                data = {"letter": item.letter, "fields": fields}
                await self._events.append(session, job_id, "material.changed", data, person.name)
            read = await readings(session, job_id, [item])
            return _as_material(item, read[item.letter].coverage)

    # --- Reading ------------------------------------------------------------------

    async def of_job(self, job_id: str) -> list[Material]:
        """Every item with its letter, also those that another one replaces."""
        async with self._database.session() as session:
            items = await items_of(session, job_id, also_replaced=True)
            read = await readings(session, job_id, items)
            return [_as_material(item, read[item.letter].coverage) for item in items]


def infer_use(item: Item, use: MaterialUse, *, is_said: bool = False) -> None:
    """A model reads out of the request what an item is for. It never replaces what a person chose,
    and counts as an assumption unless their words say it (`is_said`). Rules bind only when a person
    says so: with their words it is their choice, and otherwise `Item.use` leaves it at facts."""
    row = item.row
    if row.use_origin != UseOrigin.CHOSEN:
        if row.quotable == (row.use not in _NOT_QUOTED):  # otherwise somebody set it by itself
            row.quotable = use not in _NOT_QUOTED
        said = UseOrigin.CHOSEN if use == MaterialUse.FOLLOW else UseOrigin.GUESSED
        row.use, row.use_origin = use, said if is_said else UseOrigin.INFERRED


async def require_own(
    session: AsyncSession, person: Person, ids: Sequence[str], vetted: Collection[str] = ()
) -> dict[str, FileRow]:
    """Only what the person added. Reading someone's job does not include reusing its files.
    `vetted` are those that somebody else, who added them, has handed over to the job.

    None of them can be deleted until the transaction ends.
    """
    if len(ids) > _MOST:
        raise Invalid(_TOO_MANY)
    query = select(FileRow).where(FileRow.id.in_(ids)).order_by(FileRow.id)
    if person.role != Role.OWNER:
        query = query.where(or_(FileRow.uploaded_by_id == person.id, FileRow.id.in_(vetted)))
    found = {row.id: row for row in await session.scalars(query.with_for_update(key_share=True))}
    if missing := set(ids) - found.keys():
        raise Invalid(
            "An attached file is no longer there, or someone else uploaded it. Attach it again.",
            file_ids=sorted(missing),
        )
    return found


def _free_path(name: str, rows: Sequence[JobFileRow]) -> str:
    """The name, or `contract (2).docx`. A project also takes the folder it is unpacked to."""
    taken = {folded(form) for row in rows for form in (row.path, unpacked(row.path))}
    path = PurePosixPath(name)
    number = 2
    while not taken.isdisjoint({folded(name), folded(unpacked(name))}):
        name = f"{path.stem} ({number}){path.suffix}"
        number += 1
    return name


def _require_free(letter: str | None, row: JobFileRow | None, rows: Sequence[JobFileRow]) -> None:
    if letter is None or (row and row.letter == letter):
        return
    if row:
        raise Invalid(f"{row.letter} and {letter} are the same file. Remove one of them.")
    if any(each.letter == letter for each in rows):
        raise Invalid(f"This job has another file as {letter} already. Reload the page.")


def _replaced(rows: Sequence[JobFileRow], new: JobFileRow, letter: str | None) -> JobFileRow | None:
    if letter is None:
        return None
    for row in rows:
        if row.letter == letter.upper() and row is not new and row.removed_at is None:
            if row.replaced_by not in (None, new.letter):
                raise Invalid(
                    f"{row.replaced_by} is used instead of {row.letter} already. Replace that one."
                )
            return row
    raise Invalid(f"There is no {letter[:10]} in this job that could be replaced.")


def _settle(row: JobFileRow, wanted: MaterialIn, old: JobFileRow | None) -> None:
    """What a new item is for. One that replaces another is for the same, unless somebody says.

    A guess never overrules what a person chose, be it for this file or for the one it replaces.
    """
    chosen = UseOrigin.CHOSEN in (row.use_origin, old and old.use_origin)
    if use := wanted.use or (None if chosen else wanted.guess):
        row.use = use
        row.use_origin = UseOrigin.CHOSEN if wanted.use else UseOrigin.GUESSED
        row.quotable = use not in _NOT_QUOTED
    elif old and row.use_origin != UseOrigin.CHOSEN:
        row.use, row.use_origin, row.quotable = old.use, old.use_origin, old.quotable
    if wanted.quotable is not None:
        row.quotable = wanted.quotable
    if wanted.show_secrets is not None:
        row.show_secrets = wanted.show_secrets


def _change(row: JobFileRow, wanted: MaterialChange) -> list[str]:
    """Apply it and name what it did. Empty when everything already was that way."""
    before = (row.use, row.use_origin), row.quotable, row.show_secrets
    if wanted.use is not None:
        if wanted.use != row.use:
            row.quotable = wanted.use not in _NOT_QUOTED
        row.use, row.use_origin = wanted.use, UseOrigin.CHOSEN
    if wanted.quotable is not None:
        row.quotable = wanted.quotable
    if wanted.show_secrets is not None:
        row.show_secrets = wanted.show_secrets
    after = (row.use, row.use_origin), row.quotable, row.show_secrets
    names = ("use", "quotable", "show_secrets")
    changed = [name for name, old, new in zip(names, before, after, strict=True) if old != new]
    return [*changed, "removed"] if wanted.removed else changed


async def _require_uncited(session: AsyncSession, item: Item) -> None:
    cited = exists().where(
        EvidenceRow.source_id == SourceRow.id,
        SourceRow.job_id == item.row.job_id,
        SourceRow.file_id == item.file.id,
    )
    if await session.scalar(select(cited)):
        raise Conflict(
            f"{item.letter} is cited, so it stays with the job. Set it to “Know it, do not quote "
            "it” if nothing may rest on it any more."
        )


def _as_material(item: Item, covered: Coverage) -> Material:
    row = item.row
    return Material(
        **dict(FileInfo.model_validate(item.file)),
        letter=row.letter,
        path=row.path,
        group=row.group,
        use=row.use,
        use_origin=row.use_origin,
        quotable=row.quotable,
        show_secrets=row.show_secrets,
        rules=[Rule.model_validate(rule) for rule in row.rules],
        covered=covered,
        replaced_by=row.replaced_by,
        added_at=row.added_at,
        command_id=row.command_id,
    )
