"""Reading what a job's sources said when they were opened."""

from fastapi import APIRouter
from sqlalchemy import select

from dobby.contract import Source, SourceText
from dobby.core.errors import NotFound
from dobby.organisation.access import require_job, taken_out
from dobby.store.tables import SourceRow

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/jobs/{job_id}/sources", tags=["sources"])


@router.get("/{source_id}")
async def read_source(
    job_id: str, source_id: str, services: ServicesDep, person: CurrentPerson
) -> SourceText:
    """The stored text, which the offsets of each piece of evidence point into."""
    async with services.database.session() as session:
        await require_job(session, person, job_id)
        row = await session.scalar(
            select(SourceRow).where(SourceRow.job_id == job_id, SourceRow.id == source_id)
        )
        gone = await taken_out(session, person, job_id)
    if row is None or row.file_id in gone:
        raise NotFound("This job has no such source.")
    text = await services.blobs.get_text(row.text_sha256)
    return SourceText(source=Source.model_validate(row), text=text)
