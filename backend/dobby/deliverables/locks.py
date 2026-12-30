"""Wording that a person decided on. The agent may write around it and never over it."""

from collections.abc import Sequence
from datetime import datetime
from typing import ClassVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.core.errors import Invalid
from dobby.store.tables import CommandRow, DeliverableRow, JobRow, LockedPassageRow

from .passages import Changes, holds, paragraphs

_MOST_NAMED = 3
_LONGEST = 600


class LockedPassageMissing(Invalid):
    """An agent's version dropped or restored wording that a person had settled."""

    code: ClassVar[str] = "locked_passage_missing"


async def released_locks(session: AsyncSession, job_id: str) -> set[str]:
    """Ids of passages that a person allowed the agent to change, for this round."""
    releases = await session.scalars(
        select(CommandRow.releases)
        .join(JobRow, JobRow.id == CommandRow.job_id)
        .where(
            JobRow.id == job_id,
            CommandRow.round == JobRow.round,
            CommandRow.withdrawn_at.is_(None),
        )
    )
    return {lock_id for each in releases for lock_id in each}


def require_locked(text: str, locks: Sequence[LockedPassageRow], filename: str) -> None:
    """Raises `LockedPassageMissing` with what the agent has to put back or take out."""
    missing = [lock for lock in locks if not lock.removed and not holds(text, lock.text)]
    restored = [lock for lock in locks if lock.removed and holds(text, lock.text)]
    if not missing and not restored:
        return
    parts = [f"This version of {filename} was not stored."]
    if missing:
        parts.append(
            f"{_people(missing)} settled the wording below, and it has to stay word for word. Put "
            f"it back, and write around it:\n{_listed(missing)}"
        )
    if restored:
        parts.append(
            f"{_people(restored)} deleted the text below. Leave it out:\n{_listed(restored)}"
        )
    parts.append("If you believe that the wording is wrong, say so to the person and ask.")
    raise LockedPassageMissing("\n".join(parts), missing=[lock.id for lock in missing])


def _people(locks: Sequence[LockedPassageRow]) -> str:
    return " and ".join(dict.fromkeys(lock.by for lock in locks))


def _listed(locks: Sequence[LockedPassageRow]) -> str:
    lines = [f"- “{lock.text[:_LONGEST]}”" for lock in locks[:_MOST_NAMED]]
    if len(locks) > _MOST_NAMED:
        lines.append(f"- and {len(locks) - _MOST_NAMED} more")
    return "\n".join(lines)


def outdated_locks(text: str, locks: Sequence[LockedPassageRow]) -> list[LockedPassageRow]:
    """Locks that the person's own later edit has replaced."""
    return [lock for lock in locks if holds(text, lock.text) is lock.removed]


def new_locks(
    deliverable_id: str,
    changes: Changes,
    kept: Sequence[LockedPassageRow],
    person: str,
    reason: str,
    now: datetime,
) -> list[LockedPassageRow]:
    """One for each changed passage that no other lock covers already."""
    wanted = [(text, False) for text in changes.written] + [(t, True) for t in changes.removed]
    return [
        LockedPassageRow(
            deliverable_id=deliverable_id,
            text=text,
            removed=removed,
            reason=reason,
            by=person,
            created_at=now,
        )
        for text, removed in dict.fromkeys(wanted)
        if not any(lock.removed is removed and holds(lock.text, text) for lock in kept)
    ]


def settled(
    row: DeliverableRow,
    text: str,
    current: str,
    kept: Sequence[LockedPassageRow],
    person: str,
    now: datetime,
) -> list[LockedPassageRow]:
    """Locks for wording that stands in the current version and that a person wants to keep."""
    passages = paragraphs(text)
    if not passages or not all(holds(current, each) for each in passages):
        raise Invalid(
            f"These words are not in the current version of {row.filename}, so they were not "
            "settled. Select them again in the newest version."
        )
    return new_locks(row.id, Changes(passages, []), kept, person, "", now)
