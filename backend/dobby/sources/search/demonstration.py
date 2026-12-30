"""Search while the scripted demonstration gateway is in use.

Its answers are about an invented town, which no real search engine knows. So the search then goes
to the invented web that comes with it, and never otherwise: what is found there is not true.
"""

import httpx2
from sqlalchemy import select

from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import GatewayRow, ModelRow

from .searxng import SearXNG


class Demonstration:
    def __init__(self, url: str, database: Database, preferences: Preferences) -> None:
        self.provider = SearXNG(httpx2.AsyncClient(trust_env=False, timeout=20), url)
        self.provider.key = "demonstration"  # its health is not that of the real one
        self._database = database
        self._preferences = preferences

    async def is_on(self) -> bool:
        """Whether the default model belongs to that gateway, as on the desk."""
        settings = await self._preferences.get()
        query = (
            select(GatewayRow.is_demo)
            .join(ModelRow, ModelRow.gateway_id == GatewayRow.id)
            .where(ModelRow.ref == settings.default_model)
        )
        async with self._database.session() as session:
            return bool(await session.scalar(query))
