"""What a worker left undone that died in the moment its job ended.

The gate ends a job in one transaction. Closing the proposals that nobody decided and giving the
lease back come after it, so a worker killed in between leaves them behind. No job that has
ended is claimed again, which is why somebody has to look for them.
"""

from sqlalchemy import exists, or_, select

from dobby.actions.records import OPEN
from dobby.contract import FINAL_STATUSES
from dobby.store.tables import ActionRow, JobRow

from .kit import Kit

ENDED = "The job has ended."


async def close_ended_jobs(kit: Kit) -> int:
    """Close open proposals of ended jobs and drop their expired leases. Returns how many jobs."""
    now = kit.clock.now()
    has_open = exists().where(ActionRow.job_id == JobRow.id, ActionRow.status.in_(OPEN))
    abandoned = JobRow.lease_owner.is_not(None) & (JobRow.lease_until <= now)
    async with kit.database.session() as session:
        found = await session.scalars(
            select(JobRow.id).where(JobRow.status.in_(FINAL_STATUSES), or_(has_open, abandoned))
        )
        job_ids = list(found)
    for job_id in job_ids:
        await kit.actions.void_open(job_id, ENDED)
        async with kit.database.session() as session:
            job = await session.get(JobRow, job_id, with_for_update=True)
            ended = job is not None and job.status in FINAL_STATUSES
            if ended and job.lease_until is not None and job.lease_until <= now:
                job.lease_owner = job.lease_until = None
    return len(job_ids)
