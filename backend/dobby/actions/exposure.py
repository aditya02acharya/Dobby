"""What a job has read and what it could therefore give away.

Private material, material that a stranger may have written, and a way out are each harmless in
pairs. Together, a stranger's text could make the job send private material away. So the action that
completes the three always asks, whatever the permission says.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, SourceKind
from dobby.store.tables import ActionRow, JobRow, SourceRow

_NAMED = 3
_WRITTEN_BY_OTHERS = frozenset({SourceKind.WEB, SourceKind.TOOL, SourceKind.FILE})


@dataclass(frozen=True)
class Exposure:
    private: bool
    untrusted: bool
    private_titles: Sequence[str] = ()
    untrusted_titles: Sequence[str] = ()
    done: Sequence[str] = ()  # where earlier actions went
    uncertain: Sequence[str] = ()  # what may already have happened at the same place

    @property
    def is_complete(self) -> bool:
        """Every action has an effect outside, so it is always the third of the three."""
        return self.private and self.untrusted

    @property
    def must_ask(self) -> bool:
        return self.is_complete or bool(self.uncertain)

    def lines(self) -> list[str]:
        """For the person who decides, as plain statements of fact."""
        lines = []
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
        if self.done:
            count = "one action" if len(self.done) == 1 else f"{len(self.done)} actions"
            places = ", ".join(dict.fromkeys(self.done[-_NAMED:]))
            lines.append(f"This job has already carried out {count} outside, last to {places}.")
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
    return Exposure(
        private=job.read_private or bool(private),
        untrusted=job.read_untrusted or bool(untrusted),
        private_titles=private,
        untrusted_titles=untrusted,
        done=[other.destination for other in others if other.status == ActionStatus.CONFIRMED],
        uncertain=[
            other.title
            for other in others
            if other.status == ActionStatus.UNKNOWN and other.destination == row.destination
        ],
    )


def _names(titles: Sequence[str]) -> str:
    if not titles:
        return ""
    more = len(titles) - _NAMED
    return f": {', '.join(titles[:_NAMED])}" + (f" and {more} more" if more > 0 else "")
