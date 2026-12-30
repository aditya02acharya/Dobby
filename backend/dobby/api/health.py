"""Whether this process can do its job. Needs no sign-in, so it says nothing private."""

from fastapi import APIRouter, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from dobby import __version__
from dobby.contract import Health

from .dependencies import ServicesDep

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(services: ServicesDep, response: Response) -> Health:
    try:
        async with services.database.session() as session:
            await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = 503
        return Health(ok=False, version=__version__, detail="The database does not answer.")
    return Health(ok=True, version=__version__)
