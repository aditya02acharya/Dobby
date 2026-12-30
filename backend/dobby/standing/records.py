"""Standing work as people see it, and who may see or change it."""

from collections.abc import Sequence

from sqlalchemy import ColumnElement, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import KeptAnswer, Limits, Person, Role, StandingWork, Trigger, TriggerKind
from dobby.core.crypto import SecretBox
from dobby.core.errors import Forbidden, NotFound
from dobby.store.tables import JobRow, StandingWorkRow

HOOKS = "/api/hooks"


def visible_to(person: Person) -> ColumnElement[bool]:
    """Owners, whoever set it up, and the people who are told about its results."""
    if person.role == Role.OWNER:
        return true()
    return or_(
        StandingWorkRow.created_by_id == person.id,
        StandingWorkRow.recipients.contains([person.id]),
    )


def may_change(row: StandingWorkRow, person: Person) -> bool:
    if person.role == Role.OWNER:
        return True
    return row.created_by_id == person.id and person.role != Role.VIEWER


async def require_standing(
    session: AsyncSession, person: Person, standing_id: str, *, change: bool = False
) -> StandingWorkRow:
    """The row, locked when it is to be changed."""
    query = select(StandingWorkRow).where(StandingWorkRow.id == standing_id, visible_to(person))
    row = await session.scalar(query.with_for_update(key_share=True) if change else query)
    if row is None:
        raise NotFound("There is no such standing work, or you may not see it.")
    if change and not may_change(row, person):
        raise Forbidden("Only the person who set this up or an owner may change it.")
    return row


class StandingReader:
    def __init__(self, secrets: SecretBox) -> None:
        self._secrets = secrets

    async def visible(self, session: AsyncSession, person: Person) -> list[StandingWork]:
        """What still runs first, by when it runs next."""
        query = (
            select(StandingWorkRow)
            .where(visible_to(person))
            .order_by(
                StandingWorkRow.active.desc(),
                StandingWorkRow.next_run_at.nulls_last(),
                StandingWorkRow.id,
            )
        )
        return await self.views(session, (await session.scalars(query)).all(), person)

    async def views(
        self, session: AsyncSession, rows: Sequence[StandingWorkRow], person: Person
    ) -> list[StandingWork]:
        latest = (
            select(JobRow.standing_id, func.max(JobRow.id))
            .where(JobRow.standing_id.in_([row.id for row in rows]))
            .group_by(JobRow.standing_id)
        )
        last_jobs = dict((await session.execute(latest)).all()) if rows else {}
        return [self._view(row, last_jobs.get(row.id), person) for row in rows]

    def _view(self, row: StandingWorkRow, last_job_id: str | None, person: Person) -> StandingWork:
        trigger = Trigger.model_validate(row.trigger)
        if trigger.kind == TriggerKind.WEBHOOK and may_change(row, person):
            # Whoever knows the address can start the work, so not everyone who reads it sees it.
            trigger.hook_path = f"{HOOKS}/{self._open(row)}"
        return StandingWork(
            id=row.id,
            title=row.title,
            request=row.request,
            trigger=trigger,
            limits=Limits.model_validate(row.limits),
            model=row.model,
            notify=row.notify,
            recipients=row.recipients,
            run_if_missed=row.run_if_missed,
            ends_at=row.ends_at,
            max_runs=row.max_runs,
            runs=row.runs,
            active=row.active,
            end_reason=row.end_reason,
            next_run_at=row.next_run_at if row.active else None,
            last_run_at=row.last_run_at,
            last_job_id=last_job_id,
            last_change=row.last_change,
            answers=[KeptAnswer.model_validate(each) for each in row.answers],
            created_at=row.created_at,
        )

    def _open(self, row: StandingWorkRow) -> str:
        return self._secrets.open(row.sealed_hook_token or "", context=hook_context(row.id))


def hook_context(standing_id: str) -> str:
    return f"standing:{standing_id}"
