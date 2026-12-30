"""The models a gateway brings with it for a first start, and taking them away again.

Only the demonstration has any. They are set where nobody has chosen a model, so that the desk
works at once. When a person connects a real gateway, the demonstration steps aside: its models
no longer stand in the settings, and the person chooses one of the real ones.
"""

from sqlalchemy import exists, select

from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import GatewayRow

from .presets import preset_named
from .registry import ModelRegistry

_ROLES = ("default_model", "review_model", "small_model")


class StarterModels:
    def __init__(
        self, database: Database, preferences: Preferences, registry: ModelRegistry
    ) -> None:
        self._database = database
        self._preferences = preferences
        self._registry = registry

    async def use(self, gateway_id: str, by: str = "environment") -> None:
        """Put the gateway's starter models where no model is set. Never replaces a choice.

        Nor does it step in while a person has connected a real gateway and is about to choose.
        """
        settings = await self._preferences.get()
        if settings.default_model is not None:
            return
        async with self._database.session() as session:
            real = exists().where(~GatewayRow.is_demo, GatewayRow.status == "ok")
            if await session.scalar(select(real)):
                return
            gateway = await session.get(GatewayRow, gateway_id)
            preset = preset_named(gateway.preset if gateway else "")
            if not (preset.first_model and preset.helpers):
                return
            names = {
                "default_model": preset.first_model,
                "review_model": preset.helpers.reviewer,
                "small_model": preset.helpers.small,
            }
            wanted = {
                role: await self._registry.ensure(session, gateway_id, name)
                for role, name in names.items()
            }
        unset = {role: ref for role, ref in wanted.items() if getattr(settings, role) is None}
        await self._preferences.put(settings.model_copy(update=unset), by=by)

    async def leave_demonstration(self, by: str) -> None:
        """Take the demonstration's models out of the settings. Its gateway stays to look at."""
        settings = await self._preferences.get()
        async with self._database.session() as session:
            demos = set(await session.scalars(select(GatewayRow.id).where(GatewayRow.is_demo)))
        played = {
            role: None
            for role in _ROLES
            if (ref := getattr(settings, role)) and ref.partition("/")[0] in demos
        }
        if played:
            await self._preferences.put(settings.model_copy(update=played), by=by)
