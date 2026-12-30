"""What a person can do about one agent of a job."""

from fastapi import APIRouter

from dobby.contract import Strand, StrandRole
from dobby.core.errors import Conflict, NotFound
from dobby.engine.handover import end_assistant
from dobby.engine.routing import AT_WORK
from dobby.organisation.access import Authority, require_job
from dobby.store.tables import StrandRow, StrandStatus

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/strands", tags=["jobs"])


@router.post("/{strand_id}/stop")
async def stop(job_id: str, strand_id: str, services: ServicesDep, person: CurrentPerson) -> Strand:
    """End one assistant. The lead gets what it has found. One that has ended stays as it is."""
    async with services.database.session() as session:
        await require_job(session, person, job_id, Authority.CHANGE, lock=True)
        row = await session.get(StrandRow, strand_id)
        if row is None or row.job_id != job_id:
            raise NotFound("This job has no such assistant. Reload the job.")
        if row.role != StrandRole.ASSISTANT:
            raise Conflict("This agent leads the job. Stop the job instead.")
        if row.status in AT_WORK:
            await end_assistant(
                session,
                services.events,
                row,
                StrandStatus.STOPPED,
                at=services.clock.now(),
                why=f"{person.name} stopped it.",
                actor=person.name,
            )
    detail = await services.jobs.detail(job_id, person)
    return next(each for each in detail.strands if each.id == strand_id)
