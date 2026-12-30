"""Gateways named in the environment, so that a fresh installation works without a setup page.

Each is set up once. It follows the environment, for example when the key is replaced there, until
a person changes or removes it.
"""

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import GatewayWrite
from dobby.core.config import Settings
from dobby.core.errors import Invalid
from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import EnvironmentGatewayRow, GatewayRow

from .cloud_addresses import settle
from .environment_sign_in import project_of, read_headers, read_secret, read_sign_in
from .gateways import Gateways
from .presets import CUSTOM, DEMO, PRESETS, preset_named, preset_wanted
from .registry import ModelRegistry
from .starter import StarterModels

log = logging.getLogger(__name__)

_ACTOR = "environment"
_INVENTED = ("demo/", "mock/", "relay/")  # how the names of the demonstration's models begin


@dataclass(frozen=True)
class _Wanted:
    origin: str
    write: GatewayWrite
    model_id: str = ""  # that the address names


@dataclass(frozen=True)
class _Followed:
    """A gateway that nobody has changed by hand since the environment named it."""

    gateway_id: str
    is_demo: bool
    is_new: bool
    model: str | None  # that is named beside it


class EnvironmentGateways:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        gateways: Gateways,
        registry: ModelRegistry,
        preferences: Preferences,
        starter: StarterModels,
    ) -> None:
        self._settings = settings
        self._database = database
        self._gateways = gateways
        self._registry = registry
        self._preferences = preferences
        self._starter = starter

    async def ensure(self) -> None:
        """Safe to run in several processes at once. Contacts no one.

        A mistake in the environment is logged, because people correct it with Dobby running.
        """
        followed: list[_Followed] = []
        for describe in (_openrouter, _any_gateway):
            try:
                if wanted := describe(self._settings):
                    followed += await self._ensure_one(wanted)
            except Invalid as problem:
                log.warning("A gateway in the environment is not set up: %s", problem.message)
        if any(each.is_new and not each.is_demo for each in followed):
            await self._starter.leave_demonstration(by=_ACTOR)
        # A real gateway before the demonstration, and of two real ones the last.
        named = [each.model for each in sorted(followed, key=lambda each: not each.is_demo)]
        default = next((model for model in reversed(named) if model), None)
        preferences = await self._preferences.get()
        if default and preferences.default_model is None:
            changed = preferences.model_copy(update={"default_model": default})
            await self._preferences.put(changed, by=_ACTOR)
        for each in followed:  # for a gateway that brings its models, when none was named
            await self._starter.use(each.gateway_id, by=_ACTOR)

    async def _ensure_one(self, wanted: _Wanted) -> list[_Followed]:
        """The gateway, or nothing when it does not follow the environment any more."""
        is_demo = wanted.write.preset == DEMO
        model_id = (self._settings.model or "").strip() or wanted.model_id
        if is_demo and not model_id.startswith(_INVENTED):
            model_id = ""  # meant for a real gateway; here nothing would answer to it
        async with self._database.session() as session:
            gateway_id, is_new = await self._set_up(session, wanted)
            if gateway_id is None:
                return []
            model = await self._registry.ensure(session, gateway_id, model_id) if model_id else None
            return [_Followed(gateway_id, is_demo, is_new, model)]

    async def _set_up(self, session: AsyncSession, wanted: _Wanted) -> tuple[str | None, bool]:
        """The gateway's id while it follows the environment, and whether it was added just now."""
        write = wanted.write
        first_time = await session.scalar(
            insert(EnvironmentGatewayRow)
            .values(origin=wanted.origin)
            .on_conflict_do_nothing()
            .returning(EnvironmentGatewayRow.origin)
        )
        row = await session.get_one(EnvironmentGatewayRow, wanted.origin)
        if first_time is None:
            if row.gateway_id is not None:
                await self._gateways.follow(session, row.gateway_id, write)
            return row.gateway_id, False
        names, addresses = [], []
        for name, base_url in await session.execute(select(GatewayRow.name, GatewayRow.base_url)):
            names.append(name)
            addresses.append(base_url)
        if write.base_url in addresses:
            return None, False  # a person was faster
        write = write.model_copy(update={"name": _free_name(write.name, names)})
        row.gateway_id = await self._gateways.insert(session, write, _ACTOR)
        return row.gateway_id, True


def _openrouter(settings: Settings) -> _Wanted | None:
    key = read_secret(settings.openrouter_api_key)
    if not key:
        return None
    preset = preset_named("openrouter")
    write = GatewayWrite(name=preset.name, preset=preset.key, base_url=preset.base_url, api_key=key)
    return _Wanted("OPENROUTER_API_KEY", write)


def _any_gateway(settings: Settings) -> _Wanted | None:
    named = preset_wanted(settings)
    if named not in PRESETS:
        raise Invalid(f'DOBBY_GATEWAY_PRESET is "{named}". Use one of: {", ".join(PRESETS)}.')
    if named == CUSTOM and not settings.gateway_url:
        return None
    # The demonstration answers where Compose started it, which the environment also says.
    its_own = settings.demo_gateway_url if named == DEMO else None
    sign_in = read_sign_in(settings)
    place = {
        "region": settings.gateway_region or "",
        "project": settings.gateway_project or project_of(sign_in),
        "location": settings.gateway_location or "",
    }
    settled = settle(named, settings.gateway_url or its_own or "", place)
    write = GatewayWrite(
        name="Gateway" if settled.preset.key == CUSTOM else settled.preset.name,
        preset=settled.preset.key,
        base_url=settled.base_url,
        api_key=None if sign_in else read_secret(settings.gateway_key) or "",
        sign_in=sign_in,
        secret_headers=read_headers(settings),
    )
    # Its own origin, so that a real address put in its place later does not turn the demonstration
    # into a gateway that is labelled as invented and is not.
    origin = "DEMONSTRATION" if named == DEMO else "DOBBY_GATEWAY"
    return _Wanted(origin, write, settled.model_id)


def _free_name(name: str, taken: list[str]) -> str:
    number, candidate = 1, name
    while candidate in taken:
        number += 1
        candidate = f"{name} {number}"
    return candidate
