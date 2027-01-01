"""What a job has read and what it could therefore give away.

Private material, material that a stranger may have written, and a way out are each harmless in
pairs. Together, a stranger's text could make the job send private material away. So the action that
completes the three always asks, whatever the permission says. So does one that may rest on a guess:
what has left cannot be put right by an answer that comes later.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, CheckStatus, Effect, Guess, SourceKind
from dobby.jobs.guesses import guesses_of, told
from dobby.store.tables import ActionRow, CheckRow, JobRow, SettingsRow, SourceRow

from .addresses import places
from .figures import OPENS_A_PAGE, read_at
from .sent_before import SentBefore, day

_NAMED = 3
_STILL_NEW = timedelta(hours=24)
_WRITTEN_BY_OTHERS = frozenset({SourceKind.WEB, SourceKind.TOOL, SourceKind.FILE})


@dataclass(frozen=True)
class Exposure:
    private: bool
    untrusted: bool
    private_titles: Sequence[str] = ()
    untrusted_titles: Sequence[str] = ()
    done: SentBefore | None = None  # by this job
    uncertain: Sequence[str] = ()  # what may already have happened at the same place
    guesses: Sequence[Guess] = ()  # those of the job that a wrong answer would change much by
    read_at: datetime | None = None  # the oldest reading of the figures in it
    faults: Sequence[str] = ()  # that the checks found in files that it sends, a sentence each
    zone: tzinfo = UTC  # in which people here read a time

    @property
    def is_complete(self) -> bool:
        """Every action has an effect outside, so it is always the third of the three."""
        return self.private and self.untrusted

    @property
    def is_repeat(self) -> bool:
        return self.done is not None and bool(self.done.again)

    @property
    def must_ask(self) -> bool:
        return self.is_complete or self.is_repeat or bool(self.uncertain) or bool(self.guesses)

    def lines(self, now: datetime) -> list[str]:
        """For the person who decides, as plain statements of fact."""
        lines = [*self.faults, *(self.done.lines(now, self.zone) if self.done else [])]
        assumed, more = told(self.guesses, most=_NAMED)
        lines += [f"{each} Nobody has confirmed it." for each in assumed]
        if more:
            things = "one more thing" if more == 1 else f"{more} more things"
            lines.append(f"It assumed {things} that nobody has confirmed.")
        if self.read_at is not None and now - self.read_at > _STILL_NEW:
            lines.append(f"The figures in it were read on {day(self.read_at, now)}.")
        if self.private:
            lines.append(f"This job has read private material{_names(self.private_titles)}.")
        if self.untrusted:
            lines.append(
                "This job has read text written by others, which could try to mislead it"
                f"{_names(self.untrusted_titles)}."
            )
        if self.is_complete:
            lines.append(
                "With this action it could send private material out on somebody else's "
                "instruction, so a person always decides."
            )
        lines += self.done.elsewhere() if self.done else []
        lines += [
            f"This may repeat an earlier action to the same place: nobody knows whether "
            f'"{title}" happened. Settle that one first.'
            for title in self.uncertain
        ]
        return lines


async def rows_of(session: AsyncSession, job_id: str) -> Sequence[ActionRow]:
    query = select(ActionRow).where(ActionRow.job_id == job_id)
    return (await session.scalars(query.order_by(ActionRow.proposed_at, ActionRow.id))).all()


async def exposure_of(session: AsyncSession, row: ActionRow) -> Exposure:
    """What carrying out this action would mean after everything the job has read and done."""
    job = await session.get_one(JobRow, row.job_id)
    others = [other for other in await rows_of(session, row.job_id) if other.id != row.id]
    sources = (
        await session.execute(
            select(SourceRow.title, SourceRow.private, SourceRow.kind)
            .where(SourceRow.job_id == job.id)
            .order_by(SourceRow.number)
        )
    ).all()
    private = [title for title, is_private, _ in sources if is_private]
    untrusted = [title for title, _, kind in sources if kind in _WRITTEN_BY_OTHERS]
    # Opening a page only reads, so no guess of the job goes out with it.
    guesses = [] if row.tool == OPENS_A_PAGE else await guesses_of(session, row.job_id)
    return Exposure(
        private=job.read_private or bool(private),
        untrusted=job.read_untrusted or bool(untrusted),
        private_titles=private,
        untrusted_titles=untrusted,
        done=SentBefore.of(row, [each for each in others if each.status == ActionStatus.CONFIRMED]),
        uncertain=[
            other.title
            for other in others
            if other.status == ActionStatus.UNKNOWN
            and places(other.destination).keys() & places(row.destination).keys()
        ],
        guesses=[each for each in guesses if each.changes != Effect.LITTLE],
        read_at=await read_at(session, row),
        faults=await _faults(session, row),
        zone=await _zone(session),
    )


async def _faults(session: AsyncSession, row: ActionRow) -> list[str]:
    """What no repair put right, one for each file: whoever says yes sends it out with that."""
    if not row.attachments:
        return []
    titles = {each["deliverable_id"]: each["title"] for each in row.payload["attachments"]}
    failed = await session.scalars(
        select(CheckRow)
        .where(
            CheckRow.job_id == row.job_id,
            CheckRow.deliverable_id.in_(titles),
            CheckRow.status == CheckStatus.FAILED,
            CheckRow.accepted_in.is_(None),
        )
        .order_by(CheckRow.id)
    )
    found: dict[str, str] = {}
    for each in failed:
        file = str(each.deliverable_id)
        found.setdefault(
            file, f"The checks of “{titles[file]}” failed: {each.plain or each.summary}"
        )
    return list(found.values())


async def _zone(session: AsyncSession) -> tzinfo:
    settings = await session.get(SettingsRow, 1)
    return ZoneInfo(settings.data.get("timezone", "UTC") if settings else "UTC")


def _names(titles: Sequence[str]) -> str:
    if not titles:
        return ""
    more = len(titles) - _NAMED
    return f": {', '.join(titles[:_NAMED])}" + (f" and {more} more" if more > 0 else "")
