"""The gateways people have set up, and whether they work."""

from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    Gateway,
    GatewayPreset,
    GatewaySignIn,
    GatewayWrite,
    Person,
    SignInMethod,
)
from dobby.core.clock import Clock
from dobby.core.crypto import SecretUnreadable
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import EnvironmentGatewayRow, GatewayRow, ModelRow

from .addresses import endpoint, host_of, normalise, with_version
from .cloud_addresses import settle
from .credentials import Credentials
from .discovery import Discovery, discover
from .environment_sign_in import project_of
from .errors import ClientNotAllowed, GatewayAddressRefused, KeyRejected, PaymentRequired
from .explanations import explain
from .failures import RequestFailed
from .preset import Listing
from .presets import DEMO, PRESETS, preset_named
from .registry import ModelRegistry
from .sign_in.tokens import Renewal
from .starter import StarterModels
from .transport import Connection, Transport

_FOR_ALL_CALLS = (KeyRejected, ClientNotAllowed, PaymentRequired, GatewayAddressRefused)
_KEEP_FRESH = timedelta(hours=24)
_PAUSE_AFTER_FAILURE = timedelta(minutes=10)
_STARTING = timedelta(minutes=10)  # after a gateway was added
_RETRY_STARTING = timedelta(seconds=30)
_QUICK = 2.0  # seconds; somebody is waiting for a page
_UNKNOWN = "There is no such gateway."


class Gateways:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        credentials: Credentials,
        transport: Transport,
        registry: ModelRegistry,
        demo_url: str | None = None,
        starter: StarterModels | None = None,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._credentials = credentials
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
            return [await self._public(session, row) for row in rows]

    async def get(self, gateway_id: str) -> Gateway:
        async with self._database.session() as session:
            return await self._public(session, await _require(session, gateway_id))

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
        row = GatewayRow(
            name=write.name, preset=write.preset, base_url="", created_at=self._clock.now()
        )
        model_id = self._write(row, write)
        session.add(row)
        await session.flush()
        if model_id:
            await self._registry.ensure(session, row.id, model_id)
        await self._changed(session, row.id, by)
        return row.id

    async def change(self, gateway_id: str, write: GatewayWrite, by: Person) -> Gateway:
        try:
            async with self._database.session() as session:
                row = await _require(session, gateway_id)
                if model_id := self._write(row, write):
                    await self._registry.ensure(session, gateway_id, model_id)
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

    async def follow(self, session: AsyncSession, gateway_id: str, write: GatewayWrite) -> None:
        """Take over a kind, address or credential that changed in the environment."""
        row = await _require(session, gateway_id)
        settled = settle(write.preset, write.base_url, _place(write))
        # The address may have been completed when its models were first asked for.
        same_address = row.base_url in (settled.base_url, with_version(settled.base_url))
        write = write.model_copy(update={"preset": settled.preset.key, "name": row.name})
        if same_address and row.preset == write.preset and self._credentials.is_same(row, write):
            return
        self._write(row, write)
        row.status = "untested"
        await self._changed(session, gateway_id, "environment")

    async def remove(self, gateway_id: str, by: Person) -> None:
        """Also forgets its models. What was spent on them stays in the ledger."""
        async with self._database.session() as session:
            await session.delete(await _require(session, gateway_id))
            await self._changed(session, gateway_id, by.name)
        self._credentials.forget(gateway_id)

    async def refresh(self, gateway_id: str) -> Gateway:
        """Ask for the models again. Problems become the gateway's status and are not raised."""
        try:
            connection = await self.connection(gateway_id)
            known = await self._registry.names(gateway_id)
            found = await discover(self._transport, connection, known)
        except RequestFailed as failure:
            failure.hide(*connection.secrets())
            error = explain(
                failure,
                gateway=connection.name,
                base_url=connection.base_url,
                refusal=connection.sign_in.refusal(connection.name),
            )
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
        """Everything needed to call it, with secrets in the clear. Never store or log this."""
        async with self._database.session() as session:
            row = await _require(session, gateway_id)
        return Connection(
            id=row.id,
            name=row.name,
            preset=preset_named(row.preset),
            base_url=row.base_url,
            sign_in=self._credentials.sign_in(row, partial(self._note_renewal, row.id)),
            headers=row.headers,
            secret_headers=self._credentials.secret_headers(row),
            no_training=row.no_training,
            zero_retention=row.zero_retention,
            status=row.status,
        )

    async def note_failure(self, connection: Connection, error: Exception) -> None:
        """Show it at the gateway when a call failed for a reason that concerns all of them."""
        if isinstance(error, _FOR_ALL_CALLS):
            await self._set_status(connection.id, "error", error.message)

    async def _note_renewal(self, gateway_id: str, renewal: Renewal) -> None:
        """When a token was last asked for, and whether one came. Never the token itself."""
        async with self._database.session() as session:
            row = await session.get(GatewayRow, gateway_id, with_for_update=True)
            if row is None:
                return
            news = row.renewed_at is None or row.renewal_detail != renewal.problem
            row.renewed_at, row.renewed_for = self._clock.now(), renewal.seconds
            row.renewal_detail = renewal.problem
            if news:
                await self._changed(session, gateway_id, "gateway")

    async def note_success(self, connection: Connection) -> None:
        if connection.status == "error":
            await self._set_status(connection.id, "ok", "")

    async def _connected(self, gateway: Gateway, by: Person) -> Gateway:
        """A person's own gateway that answers takes the place of the demonstration."""
        has_models = gateway.model_count or preset_named(gateway.preset).listing != Listing.MODELS
        real = gateway.status == "ok" and has_models and not gateway.is_demo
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

    async def _public(self, session: AsyncSession, row: GatewayRow) -> Gateway:
        count = select(func.count()).where(ModelRow.gateway_id == row.id, ModelRow.listed)
        found = await session.scalar(count) or 0
        sign_in = self._credentials.public(row)
        return Gateway(
            id=row.id,
            name=row.name,
            preset=row.preset,
            base_url=row.base_url,
            key_hint=row.key_hint,
            headers=row.headers,
            secret_headers=sorted(row.secret_headers),
            sign_in=sign_in,
            tested=_tested(row, sign_in, found) if row.status == "ok" else "",
            data_policy=_data_policy(row),
            no_training=row.no_training,
            keeps_from_training=row.no_training or preset_named(row.preset).routes_providers,
            zero_retention=row.zero_retention,
            status=row.status,
            status_detail=row.status_detail,
            model_count=found,
            refreshed_at=row.refreshed_at,
            is_demo=row.is_demo,
        )

    def _write(self, row: GatewayRow, write: GatewayWrite) -> str:
        """Take over what a person entered. Returns a model that the address named, if any."""
        self._credentials.check_method(row, write)
        settled = settle(write.preset, write.base_url, _place(write))
        write = write.model_copy(update={"preset": settled.preset.key})
        self._credentials.write(row, write, settled.base_url)  # compares with the old address
        row.name, row.preset = write.name.strip(), settled.preset.key
        row.base_url = settled.base_url
        row.no_training, row.zero_retention = write.no_training, write.zero_retention
        row.is_demo = row.preset == DEMO
        return settled.model_id


def _place(write: GatewayWrite) -> dict[str, str]:
    """A service account's file names its project, so nobody has to enter that again."""
    if write.place.get("project"):
        return write.place
    return write.place | {"project": project_of(write.sign_in)}


async def _require(session: AsyncSession, gateway_id: str) -> GatewayRow:
    row = await session.get(GatewayRow, gateway_id)
    if row is None:
        raise NotFound(_UNKNOWN)
    return row


def _tested(row: GatewayRow, sign_in: GatewaySignIn, models: int) -> str:
    """What the last test went through, step by step."""
    listing = preset_named(row.preset).listing
    steps = []
    if sign_in.renews and sign_in.valid_minutes is not None:
        who = {SignInMethod.GOOGLE: "Google", SignInMethod.ENTRA: "Entra"}
        name = who.get(sign_in.method, "The token server")
        steps.append(f"{name} gave a token, valid for {sign_in.valid_minutes} minutes.")
    if listing != Listing.NONE:
        steps.append("The gateway accepted it." if steps else "The gateway answers.")
    if listing == Listing.MODELS:
        steps.append(f"{models} model{'' if models == 1 else 's'} found.")
    return " ".join(steps)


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
