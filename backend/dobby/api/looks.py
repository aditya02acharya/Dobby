"""What a file looks like, for the row in which a person says that a result should look like it."""

from fastapi import APIRouter

from dobby.contract import Look
from dobby.core.errors import NotFound
from dobby.organisation.access import require_file

from .dependencies import CurrentPerson, ServicesDep

router = APIRouter(prefix="/files", tags=["files"])


@router.get("/{file_id}/look")
async def read_look(file_id: str, services: ServicesDep, person: CurrentPerson) -> Look:
    """Its colours, typefaces and layouts, and none of its words."""
    async with services.database.session() as session:
        file = await require_file(session, person, file_id)
    row = await services.looks.of_file(file)
    if row is None:
        raise NotFound("Dobby can take a look from PowerPoint and Word files. This is neither.")
    if row.problem:
        raise NotFound(row.problem)
    return Look.model_validate(row.look)
