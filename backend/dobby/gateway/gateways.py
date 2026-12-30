"""The gateways people have set up, and whether they work."""

from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Gateway, GatewayPreset, GatewayWrite, Person
from dobby.core.clock import Clock
from dobby.core.crypto import SecretBox, SecretUnreadable
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import EnvironmentGatewayRow, GatewayRow, ModelRow

from .addresses import endpoint, host_of, normalise, with_version
from .discovery import Discovery, discover
from .errors import ClientNotAllowed, KeyRejected, PaymentRequired
from .failures import RequestFailed, explain
from .presets import DEMO, PRESETS, preset_named
from .registry import ModelRegistry
from .starter import StarterModels
from .transport import Connection, Transport

_KEEP_FRESH = timedelta(hours=24)
_PAUSE_AFTER_FAILURE = timedelta(minutes=10)
_STARTING = timedelta(minutes=10)  # after a gateway was added
_RETRY_STARTING = timedelta(seconds=30)
_MOST_HEADERS = 20
_QUICK = 2.0  # seconds; somebody is waiting for a page
_UNKNOWN = "There is no such gateway."
# Headers are shown to everyone who is signed in, and one of them says who is calling.
_NOT_AS_HEADER = ("authorization", "cookie", "key", "token", "secret", "password")


class Gateways:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        secrets: SecretBox,
        transport: Transport,
        registry: ModelRegistry,
        demo_url: str | None = None,
        starter: StarterModels | None = None,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._secrets = secrets
        self._transport = transport
        self._registry = registry
        self._demo_url = demo_url
        self._starter = starter
        self._leave_alone: dict[str, datetime] = {}

    async def presets(self) -> list[GatewayPreset]:
        """Those to choose from. The demonstration is offered only while it runs."""
        offered = [preset.public() for key, preset in PRESETS.items() if key != DEMO]
        if self._demo_url is None:
            return offered
        try:
            base_url = normalise(self._demo_url)
            await self._transport.get_public(endpoint(base_url, "/models"), seconds=_QUICK)
        except Invalid, RequestFailed:
            return offered
        return [*offered, replace(PRESETS[DEMO], base_url=base_url).public()]

    async def all(self) -> list[Gateway]:
        async with self._database.session() as session:
            rows = await session.scalars(select(GatewayRow).order_by(GatewayRow.created_at))
            return [await _public(session, row) for row in rows]

    async def get(self, gateway_id: str) -> Gateway:
        async with self._database.session() as session:
            return await _public(session, await _require(session, gateway_id))

    async def add(self, write: GatewayWrite, by: Person) -> Gateway:
        """Store it and ask for its models. A gateway that does not answer is kept, and says why."""
        try:
            async with self._database.session() as session:
                gateway_id = await self.insert(session, write, by.name)
        except IntegrityError as error:
            raise _taken(write.name) from error
        return await self._connected(await self.refresh(gateway_id), by)

    async def insert(self, session: AsyncSession, write: GatewayWrite, by: str) -> str:
        """Store it in the caller's transaction, without contacting it. Returns its id."""
        preset = preset_named(write.preset)
        if preset.needs_key and not (write.api_key or "").strip():
            raise Invalid(f"{preset.name} needs an API key.")
        row = GatewayRow(
            name=write.name.strip(), preset=preset.key, base_url="", created_at=self._clock.now()
        )
        self._write(row, write)
        session.add(row)
        await session.flush()
        await self._changed(session, row.id, by)
        return row.id

    async def change(self, gateway_id: str, write: GatewayWrite, by: Person) -> Gateway:
        try:
            async with self._database.session() as session:
                row = await _require(session, gateway_id)
                self._write(row, write)
                # It is the person's now, and no longer follows the environment.
                await session.execute(
                    update(EnvironmentGatewayRow)
                    .where(EnvironmentGatewayRow.gateway_id == gateway_id)
                    .values(gateway_id=None)
                )
                await self._changed(session, gateway_id, by.name)
        except IntegrityError as error:
            raise _taken(write.name) from error
        return await self._connected(await self.refresh(gateway_id), by)

    async def follow(self, session: AsyncSession, gateway_id: str, base_url: str, key: str) -> None:
        """Take over an address or key that changed in the environment."""
        row = await _require(session, gateway_id)
        try:
            known_key = self._key(row)
        except SecretUnreadable:
            known_key = None  # the master key was replaced, so seal it again
        # The address may have been completed when its models were first asked for.
        same_address = row.base_url in (base_url, with_version(base_url))
        if same_address and (known_key or "") == key:
            return
        row.base_url, row.status = base_url, "untested"
        self._seal(row, key)
        await self._changed(session, gateway_id, "environment")

    async def remove(self, gateway_id: str, by: Person) -> None:
        """Also forgets its models. What was spent on them stays in the ledger."""
        async with self._database.session() as session:
            await session.delete(await _require(session, gateway_id))
            await self._changed(session, gateway_id, by.name)

    async def refresh(self, gateway_id: str) -> Gateway:
        """Ask for the models again. Problems become the gateway's status and are not raised."""
        try:
            connection = await self.connection(gateway_id)
            found = await discover(self._transport, connection)
        except RequestFailed as failure:
            failure.hide(connection.key)
            error = explain(failure, gateway=connection.name, base_url=connection.base_url)
            await self._set_status(gateway_id, "error", str(error))
        except SecretUnreadable as error:
            await self._set_status(gateway_id, "error", error.message)
        else:
            await self._store_found(gateway_id, found)
        return await self.get(gateway_id)

    async def refresh_stale(self) -> None:
        """Ask gateways that are new, never answered, or were not asked for a day. Prices change.

        Meant to run every minute: one that fails is left alone for a while.
        """
        now = self._clock.now()
        stale = select(GatewayRow.id, GatewayRow.created_at).where(
            or_(
                GatewayRow.status == "untested",
                GatewayRow.refreshed_at.is_(None),
                GatewayRow.refreshed_at < now - _KEEP_FRESH,
            )
        )
        async with self._database.session() as session:
            found = (await session.execute(stale)).all()
        for gateway_id, created_at in found:
            if self._leave_alone.get(gateway_id, now) > now:
                continue
            # A gateway that was only just set up may still be starting, like Dobby itself.
            patience = _PAUSE_AFTER_FAILURE if now - created_at > _STARTING else _RETRY_STARTING
            self._leave_alone[gateway_id] = now + patience
            try:
                await self.refresh(gateway_id)
            except NotFound:
                pass  # removed meanwhile

    async def connection(self, gateway_id: str) -> Connection:
        """Everything needed to call it, with the key in the clear. Never store or log this."""
        async with self._database.session() as session:
            row = await _require(session, gateway_id)
        return Connection(
            id=row.id,
            name=row.name,
            preset=preset_named(row.preset),
            base_url=row.base_url,
            key=self._key(row),
            headers=row.headers,
            no_training=row.no_training,
            zero_retention=row.zero_retention,
            status=row.status,
        )

    async def note_failure(self, connection: Connection, error: Exception) -> None:
        """Show it at the gateway when a call failed for a reason that concerns all of them."""
        if isinstance(error, KeyRejected | ClientNotAllowed | PaymentRequired):
            await self._set_status(connection.id, "error", error.message)

    async def note_success(self, connection: Connection) -> None:
        if connection.status == "error":
            await self._set_status(connection.id, "ok", "")

    async def _connected(self, gateway: Gateway, by: Person) -> Gateway:
        """A person's own gateway that answers takes the place of the demonstration."""
        real = gateway.status == "ok" and gateway.model_count and not gateway.is_demo
        if self._starter and real:
            await self._starter.leave_demonstration(by.name)
        return gateway

    async def _store_found(self, gateway_id: str, found: Discovery) -> None:
        async with self._database.session() as session:
            # Locked, because a person and the worker may be doing this at the same time.
            row = await session.get(GatewayRow, gateway_id, with_for_update=True)
            if row is None:
                raise NotFound(_UNKNOWN)
            if host_of(row.base_url) == host_of(found.base_url):
                row.base_url = found.base_url
            row.status, row.status_detail = "ok", found.remark
            row.refreshed_at = self._clock.now()
            await self._registry.replace_list(session, gateway_id, found.models, found.catalog)
            await self._changed(session, gateway_id, "gateway")

    async def _set_status(self, gateway_id: str, status: str, detail: str) -> None:
        async with self._database.session() as session:
            changed = await session.scalar(
                update(GatewayRow)
                .where(
                    GatewayRow.id == gateway_id,
                    (GatewayRow.status != status) | (GatewayRow.status_detail != detail),
                )
                .values(status=status, status_detail=detail)
                .returning(GatewayRow.id)
            )
            if changed:
                await self._changed(session, gateway_id, "gateway")

    async def _changed(self, session: AsyncSession, gateway_id: str, by: str) -> None:
        await self._events.append(session, None, "gateway.changed", {"gateway": gateway_id}, by)

    def _write(self, row: GatewayRow, write: GatewayWrite) -> None:
        base_url = normalise(write.base_url)
        _check_headers(write.headers)
        moved = bool(row.sealed_key) and host_of(row.base_url) != host_of(base_url)
        if moved and write.api_key is None:
            raise Invalid(
                "Enter the key again: the address now belongs to another server, and a key is "
                "only sent to the one it was entered for."
            )
        row.name, row.preset = write.name.strip(), preset_named(write.preset).key
        row.base_url, row.headers = base_url, write.headers
        row.no_training, row.zero_retention = write.no_training, write.zero_retention
        row.is_demo = row.preset == DEMO
        if write.api_key is not None:
            self._seal(row, write.api_key.strip())

    def _seal(self, row: GatewayRow, key: str) -> None:
        """Bound to this gateway and host. An empty key removes the one there was."""
        row.sealed_key = self._secrets.seal(key, context=_context(row)) if key else None
        row.key_hint = key[-4:] if len(key) >= 12 else ""

    def _key(self, row: GatewayRow) -> str | None:
        if row.sealed_key is None:
            return None
        return self._secrets.open(row.sealed_key, context=_context(row))


def _context(row: GatewayRow) -> str:
    return f"gateway:{row.id}:{host_of(row.base_url)}"


def _check_headers(headers: dict[str, str]) -> None:
    if len(headers) > _MOST_HEADERS:
        raise Invalid(f"A gateway can have at most {_MOST_HEADERS} headers.")
    for name, value in headers.items():
        if not name.isascii() or not name.replace("-", "").replace("_", "").isalnum():
            raise Invalid(f'"{name}" is not a name for a header.')
        if not value.isascii() or not value.isprintable():
            raise Invalid(f'The header "{name}" has characters that cannot be sent.')
        if name.lower() == "user-agent":
            raise Invalid("Dobby always says that it is Dobby, so this header cannot be set.")
        if any(word in name.lower() for word in _NOT_AS_HEADER):
            raise Invalid(
                f'Put the credential in the key field and not in the header "{name}": headers are '
                "visible to everyone who is signed in."
            )


async def _require(session: AsyncSession, gateway_id: str) -> GatewayRow:
    row = await session.get(GatewayRow, gateway_id)
    if row is None:
        raise NotFound(_UNKNOWN)
    return row


async def _public(session: AsyncSession, row: GatewayRow) -> Gateway:
    count = select(func.count()).where(ModelRow.gateway_id == row.id, ModelRow.listed)
    return Gateway(
        id=row.id,
        name=row.name,
        preset=row.preset,
        base_url=row.base_url,
        key_hint=row.key_hint,
        headers=row.headers,
        data_policy=_data_policy(row),
        no_training=row.no_training,
        zero_retention=row.zero_retention,
        status=row.status,
        status_detail=row.status_detail,
        model_count=await session.scalar(count) or 0,
        refreshed_at=row.refreshed_at,
        is_demo=row.is_demo,
    )


def _data_policy(row: GatewayRow) -> str:
    """What is really done about privacy, as opposed to what was ticked."""
    preset = preset_named(row.preset)
    if preset.is_local and row.no_training:
        return "Runs on your own server."
    if preset.routes_providers:
        asked = ["do not train on your data"] if row.no_training else []
        asked += ["keep nothing after answering"] if row.zero_retention else []
        if not asked:
            return "Any provider may be used, including ones that train on your data."
        return f"With every request, Dobby asks for providers that {' and '.join(asked)}."
    if row.no_training:
        return "You stated that this gateway does not train on your data. Dobby cannot enforce it."
    return "This gateway may train on your data."


def _taken(name: str) -> Conflict:
    return Conflict(f'There already is a gateway named "{name.strip()}".')
