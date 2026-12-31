"""How much of what the agent can read at once people's words take, for whoever is about to add
more."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import EffectiveLimits, StrandRole
from dobby.core.errors import NotFound
from dobby.gateway.registry import ModelRegistry
from dobby.store.tables import JobRow, StrandRow

from .agreement import agreement, share
from .records import load_agreed
from .view import window_of


class SaidShare:
    def __init__(self, models: ModelRegistry) -> None:
        self._models = models

    async def of_job(self, session: AsyncSession, job: JobRow, limits: EffectiveLimits) -> float:
        lead = await session.scalar(
            select(StrandRow).where(StrandRow.job_id == job.id, StrandRow.role == StrandRole.LEAD)
        )
        if lead is None:
            return 0
        try:
            room = window_of(await self._models.get(job.model)).room
        except NotFound:  # the model is gone, and the job says so itself
            return 0
        agreed = await load_agreed(session, job, lead)
        return share(agreement(agreed, limits, room, zone="UTC"), room)
