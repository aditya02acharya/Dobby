"""Gateways named in the environment, so that a fresh installation works without a setup page.

Each is set up once. It follows the environment, for example when the key is replaced there, until
a person changes or removes it.
"""

import logging
from dataclasses import dataclass

from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import GatewayWrite
from dobby.core.config import Settings
from dobby.core.errors import Invalid
from dobby.organisation.preferences import Preferences
from dobby.store.session import Database
from dobby.store.tables import EnvironmentGatewayRow, GatewayRow

from .addresses import normalise
from .gateways import Gateways
from .presets import CUSTOM, DEMO, PRESETS, preset_named
from .registry import ModelRegistry
from .starter import StarterModels

log = logging.getLogger(__name__)

_ACTOR = "environment"


@dataclass(frozen=True)
class _Wanted:
    origin: str
    write: GatewayWrite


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
        default: str | None = None
        followed: list[str] = []
        for describe in (_openrouter, _any_gateway):
            try:
                if wanted := describe(self._settings):
                    gateway_id, named = await self._ensure_one(wanted)
                    default = named or default  # the last one counts
                    followed += [gateway_id] if gateway_id else []
            except Invalid as problem:
                log.warning("A gateway in the environment is not set up: %s", problem.message)
        preferences = await self._preferences.get()
        if default and preferences.default_model is None:
            changed = preferences.model_copy(update={"default_model": default})
            await self._preferences.put(changed, by=_ACTOR)
        for gateway_id in followed:  # for a gateway that brings its models, when none was named
            await self._starter.use(gateway_id, by=_ACTOR)

    async def _ensure_one(self, wanted: _Wanted) -> tuple[str | None, str | None]:
        """The gateway while it follows the environment, and the model that is named beside it."""
        model_id = (self._settings.model or "").strip()
        async with self._database.session() as session:
            gateway_id = await self._set_up(session, wanted)
            if gateway_id and model_id:
                return gateway_id, await self._registry.ensure(session, gateway_id, model_id)
        return gateway_id, None

    async def _set_up(self, session: AsyncSession, wanted: _Wanted) -> str | None:
        """The id of the gateway while it follows the environment, and None when it does not."""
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
                key = write.api_key or ""
                await self._gateways.follow(session, row.gateway_id, write.base_url, key)
            return row.gateway_id
        names, addresses = [], []
        for name, base_url in await session.execute(select(GatewayRow.name, GatewayRow.base_url)):
            names.append(name)
            addresses.append(base_url)
        if write.base_url in addresses:
            return None  # a person was faster
        write = write.model_copy(update={"name": _free_name(write.name, names)})
        row.gateway_id = await self._gateways.insert(session, write, _ACTOR)
        return row.gateway_id


def _openrouter(settings: Settings) -> _Wanted | None:
    key = _read(settings.openrouter_api_key)
    if not key:
        return None
    preset = preset_named("openrouter")
    write = GatewayWrite(name=preset.name, preset=preset.key, base_url=preset.base_url, api_key=key)
    return _Wanted("OPENROUTER_API_KEY", write)


def _any_gateway(settings: Settings) -> _Wanted | None:
    named = (settings.gateway_preset or CUSTOM).strip().lower()
    if named not in PRESETS:
        raise Invalid(f'DOBBY_GATEWAY_PRESET is "{named}". Use one of: {", ".join(PRESETS)}.')
    if named == CUSTOM and not settings.gateway_url:
        return None
    preset = PRESETS[named]
    # The demonstration answers where Compose started it, which the environment also says.
    its_own = settings.demo_gateway_url if named == DEMO else None
    write = GatewayWrite(
        name="Gateway" if named == CUSTOM else preset.name,
        preset=preset.key,
        base_url=normalise(settings.gateway_url or its_own or preset.public().base_url),
        api_key=_read(settings.gateway_key),
    )
    return _Wanted("DOBBY_GATEWAY", write)


def _read(secret: SecretStr | None) -> str | None:
    return None if secret is None else secret.get_secret_value().strip()


def _free_name(name: str, taken: list[str]) -> str:
    number, candidate = 1, name
    while candidate in taken:
        number += 1
        candidate = f"{name} {number}"
    return candidate
