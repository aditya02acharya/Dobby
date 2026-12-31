"""The sentences that later jobs go by, under the control of the people whose they are.

A sentence belongs to one person and serves that person's jobs only. To serve everybody's, it has
to have been tried on unfamiliar tasks, and an owner then decides with the result in sight.
"""

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy import text as sql
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Kept, KeptVersion, KeptWrite, Person, Role, Trial
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Forbidden, Invalid, NotFound
from dobby.core.secrets import find_secrets
from dobby.organisation.access import require_job, visible_to
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, KeptRow, KeptVersionRow, SuggestionRow, TrialRow

from .trials import begin_trial, latest_trials, was_tried

MOST = 20  # for one person, and as many for everybody: triage reads them all
_FULL = (
    f"are {MOST} sentences already, and every job reads all of them. Forget one that is no longer "
    "needed."
)
# Marks that nobody sees, and in which words can be hidden from the owner who decides. The two that
# join or part letters in Persian, Hindi and pictures are not among them.
_HIDDEN = re.compile(
    r"[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\ufeff\U000e0000-\U000e007f]"
)
_LOCK = 4_120_713  # any number that nothing else in this database locks


class KeptSentences:
    def __init__(
        self, database: Database, events: EventLog, clock: Clock, preferences: Preferences
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences

    async def visible(self, person: Person) -> list[Kept]:
        """A person's own and everybody's, and for an owner what others offer. The newest first."""
        query = select(KeptRow).where(_seen_by(person), await self.in_force())
        async with self._database.session() as session:
            rows = (await session.scalars(query.order_by(KeptRow.id.desc()))).all()
            return await _views(session, list(rows), person)

    async def keep(self, write: KeptWrite, person: Person) -> Kept:
        async with self._database.session() as session:
            if write.job_id is not None:
                await require_job(session, person, write.job_id)
            row = await self.add(session, write, person)
            return (await _views(session, [row], person))[0]

    async def add(
        self,
        session: AsyncSession,
        write: KeptWrite,
        person: Person,
        *,
        evidence: str = "",
        suggested_by: str = "",
    ) -> KeptRow:
        text = _usable(write.text)
        await _require_new(session, text, person.id)
        await _require_room(session, person.id)
        now = self._clock.now()
        row = KeptRow(
            person_id=person.id,
            by=person.name,
            text=text,
            about=write.about,
            kinds=_plain_kinds(write),
            suggested_by=suggested_by,
            job_id=write.job_id,
            evidence=evidence,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        await self._note(session, row, person)
        return row

    async def change(self, kept_id: str, write: KeptWrite, person: Person) -> Kept:
        """Correct a sentence. The earlier wording is kept."""
        async with self._database.session() as session:
            row = await _require_own(session, kept_id, person)
            text = _usable(write.text)
            await _require_new(session, text, row.person_id, but=row.id)
            row.text, row.about, row.kinds = text, write.about, _plain_kinds(write)
            await self._changed(session, row, person)
            return (await _views(session, [row], person))[0]

    async def forget(self, kept_id: str, person: Person) -> None:
        """With its history, its trials, and what running jobs were told of it."""
        async with self._database.session() as session:
            row = await _require_own(session, kept_id, person)
            await session.delete(row)
            await session.execute(delete(TrialRow).where(TrialRow.subject == kept_id))
            await self._events.append(
                session, None, "kept.changed", {"id": kept_id, "removed": True}, person.name
            )

    async def versions(self, kept_id: str, person: Person) -> list[KeptVersion]:
        query = (
            select(KeptVersionRow)
            .where(KeptVersionRow.kept_id == kept_id)
            .order_by(KeptVersionRow.version.desc())
        )
        async with self._database.session() as session:
            await _require_own(session, kept_id, person)
            return [KeptVersion.model_validate(row) for row in await session.scalars(query)]

    async def revert(self, kept_id: str, version: int, person: Person) -> Kept:
        """Go back to an earlier wording. This is a change too, so it can be undone as well."""
        async with self._database.session() as session:
            row = await _require_own(session, kept_id, person)
            earlier = await session.get(KeptVersionRow, (kept_id, version))
            if earlier is None:
                raise NotFound(f"This sentence has no version {version}.")
            row.text, row.about, row.kinds = earlier.text, earlier.about, earlier.kinds
            await self._changed(session, row, person)
            return (await _views(session, [row], person))[0]

    async def offer(self, kept_id: str, person: Person) -> Kept:
        """For everybody's jobs. It is tried first, unless these words have been."""
        async with self._database.session() as session:
            row = await _require_own(session, kept_id, person)
            if row.person_id is None:
                raise Conflict("Everybody's jobs go by this already.")
            await self._try(session, row)
            row.offered = True
            await self._tell(session, row, person)
            return (await _views(session, [row], person))[0]

    async def withdraw(self, kept_id: str, person: Person) -> None:
        """An owner says no, or the person it belongs to keeps it to themselves. It goes on serving
        that person's jobs."""
        async with self._database.session() as session:
            row = await _require(session, kept_id, person, lock=True)
            if not row.offered:
                return
            row.offered = False
            await self._tell(session, row, person)

    async def share(self, kept_id: str, owner: Person) -> Kept:
        """Let everybody's jobs go by it from now on."""
        async with self._database.session() as session:
            row = await _require(session, kept_id, owner, lock=True)
            if not row.offered:
                raise Conflict("Nobody offers this for everybody's jobs any more.")
            if not await was_tried(session, row):
                raise Conflict("It is tried first. Decide when the result is there.")
            await _require_new(session, row.text, None, but=row.id)
            await _require_room(session, None)
            row.person_id, row.offered = None, False
            await _drop_private_wordings(session, row)
            await self._tell(session, row, owner)
            return (await _views(session, [row], owner))[0]

    async def unshare(self, kept_id: str, owner: Person) -> Kept:
        """Back to one person's jobs: those of the owner who says so."""
        async with self._database.session() as session:
            row = await _require(session, kept_id, owner, lock=True)
            if row.person_id is not None:
                raise Conflict("Everybody's jobs do not go by this any more.")
            row.person_id, row.by = owner.id, owner.name
            await self._tell(session, row, owner)
            return (await _views(session, [row], owner))[0]

    async def expire(self) -> int:
        """Forget what no job has used, and nobody has changed, for as long as the organisation
        keeps such things, and the trials of sentences that went with their person."""
        async with self._database.session() as session:
            gone = (
                await session.scalars(
                    delete(KeptRow).where(~await self.in_force()).returning(KeptRow.id)
                )
            ).all()
            if gone:
                await self._events.append(session, None, "kept.changed", {"expired": len(gone)})
            left_over = TrialRow.subject.startswith(
                "kpt_", autoescape=True
            ) & TrialRow.subject.not_in(select(KeptRow.id))
            await session.execute(delete(TrialRow).where(left_over))
            if since := await self._since():
                await session.execute(delete(SuggestionRow).where(SuggestionRow.at < since))
        return len(gone)

    async def in_force(self) -> ColumnElement[bool]:
        """A condition on `KeptRow`. What has expired is out of use before it is deleted."""
        since = await self._since()
        if since is None:
            return KeptRow.id.is_not(None)
        return func.greatest(KeptRow.updated_at, KeptRow.last_used_at) > since

    async def _since(self) -> datetime | None:
        days = (await self._preferences.get()).organisation.memory_retention_days
        return None if days is None else self._clock.now() - timedelta(days=days)

    async def _changed(self, session: AsyncSession, row: KeptRow, person: Person) -> None:
        row.version += 1
        row.updated_at = self._clock.now()
        if row.person_id is None and not await was_tried(session, row):
            # Everybody's jobs go by words that were tried, so these wait like any others.
            row.person_id, row.by, row.offered = person.id, person.name, True
        if row.offered:
            await self._try(session, row)
        await self._note(session, row, person)

    async def _try(self, session: AsyncSession, row: KeptRow) -> None:
        model = (await self._preferences.get()).default_model
        await begin_trial(session, row, model, self._clock.now())

    async def _note(self, session: AsyncSession, row: KeptRow, person: Person) -> None:
        session.add(
            KeptVersionRow(
                kept_id=row.id,
                version=row.version,
                text=row.text,
                about=row.about,
                kinds=row.kinds,
                author=person.name,
                created_at=row.updated_at,
            )
        )
        await self._tell(session, row, person)

    async def _tell(self, session: AsyncSession, row: KeptRow, person: Person) -> None:
        await session.flush()
        await self._events.append(session, None, "kept.changed", {"id": row.id}, person.name)


async def _views(session: AsyncSession, rows: list[KeptRow], person: Person) -> list[Kept]:
    trials = await latest_trials(session, rows)
    jobs = select(JobRow.id, JobRow.title).where(
        JobRow.id.in_([row.job_id for row in rows if row.job_id]), visible_to(person)
    )
    titles = {row.id: row.title for row in await session.execute(jobs)}
    return [_view(row, person, trials.get(row.id), titles) for row in rows]


def _view(row: KeptRow, person: Person, trial: TrialRow | None, titles: dict[str, str]) -> Kept:
    # The evidence quotes the job, and everybody's sentences are read by people who may not see it.
    is_open = row.job_id in titles
    values: dict[str, Any] = {
        "yours": row.person_id == person.id,
        "everybody": row.person_id is None,
        "suggested": bool(row.suggested_by),
        "job_id": row.job_id if is_open else None,
        "job_title": titles.get(row.job_id or "", ""),
        "evidence": row.evidence if is_open else "",
        "trial": trial and Trial.model_validate(trial),
    }
    own = {name: getattr(row, name) for name in Kept.model_fields if name not in values}
    return Kept(**own, **values)


def _seen_by(person: Person) -> ColumnElement[bool]:
    seen = or_(KeptRow.person_id.is_(None), KeptRow.person_id == person.id)
    return seen | KeptRow.offered if person.role == Role.OWNER else seen


async def _require(
    session: AsyncSession, kept_id: str, person: Person, *, lock: bool = False
) -> KeptRow:
    query = select(KeptRow).where(KeptRow.id == kept_id, _seen_by(person))
    row = await session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise NotFound("This sentence is no longer kept.")
    return row


async def _require_own(session: AsyncSession, kept_id: str, person: Person) -> KeptRow:
    """To change it: one's own, and for an owner everybody's."""
    row = await _require(session, kept_id, person, lock=True)
    if row.person_id is None and person.role != Role.OWNER:
        raise Forbidden("Everybody's jobs go by this. Ask an owner to change it.")
    if row.person_id not in (None, person.id):
        raise Forbidden(f"This is {row.by}'s. You can say yes or no to it, and not change it.")
    return row


async def _require_new(
    session: AsyncSession, text: str, person_id: str | None, *, but: str = ""
) -> None:
    """Holds the list until the end of the transaction, so that of two at once the second sees the
    first."""
    await session.execute(sql("SELECT pg_advisory_xact_lock(:lock)"), {"lock": _LOCK})
    same = _of(person_id) & (func.lower(KeptRow.text) == text.lower()) & (KeptRow.id != but)
    if await session.scalar(select(KeptRow.id).where(same).limit(1)):
        raise Conflict("This is kept already, in the same words.")


async def _require_room(session: AsyncSession, person_id: str | None) -> None:
    count = await session.scalar(select(func.count()).where(_of(person_id)))
    if (count or 0) >= MOST:
        raise Conflict(f"{'These' if person_id else 'For everybody there'} {_FULL}")


async def _drop_private_wordings(session: AsyncSession, row: KeptRow) -> None:
    """Whoever wrote it offered these words, and not those that it had before."""
    offered = select(TrialRow.candidate).where(TrialRow.subject == row.id)
    await session.execute(
        delete(KeptVersionRow).where(
            KeptVersionRow.kept_id == row.id, KeptVersionRow.text.not_in(offered)
        )
    )


def _of(person_id: str | None) -> ColumnElement[bool]:
    return KeptRow.person_id.is_(None) if person_id is None else KeptRow.person_id == person_id


def plain_sentence(text: str) -> str:
    """On one line, and nothing in it that a person would not see."""
    return " ".join(_HIDDEN.sub("", text).split())


def _plain_kinds(write: KeptWrite) -> list[str]:
    return sorted({kind.value for kind in write.kinds})


def _usable(text: str) -> str:
    plain = plain_sentence(text)
    if len(plain) < 3:
        raise Invalid("Write down what later jobs should go by.")
    if find_secrets(plain):
        raise Invalid("This has a password or a key in it, and models would read it. Leave it out.")
    return plain
