"""The models of all gateways, and what is known about them."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ModelEdit, ModelInfo, Person, Provenance
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import GatewayRow, ModelFactRow, ModelRow

from .cards import ListedModel, family_of
from .facts import Facts, Field
from .presets import preset_named

_MILLION = Decimal(1_000_000)
_BATCH = 1_000  # rows in one statement
_PER_MILLION = {
    "input_usd_per_million": Field.INPUT_USD,
    "output_usd_per_million": Field.OUTPUT_USD,
    "cached_usd_per_million": Field.CACHED_USD,
}
_AS_IS = {
    "context_tokens": Field.CONTEXT,
    "profile": Field.PROFILE,
    "makes_pages": Field.PAGES,
    "wire": Field.WIRE,
}


@dataclass(frozen=True)
class KnownModel:
    ref: str
    gateway_id: str
    model_id: str
    name: str
    enabled: bool
    facts: Facts


class ModelRegistry:
    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock

    async def find(self, query: str = "", gateway_id: str | None = None) -> list[ModelInfo]:
        """Models that a gateway still offers or a person named or edited, by name."""
        wanted = select(ModelRow, GatewayRow.name, GatewayRow.preset).join(
            GatewayRow, GatewayRow.id == ModelRow.gateway_id
        )
        if gateway_id:
            wanted = wanted.where(ModelRow.gateway_id == gateway_id)
        for word in query.split():
            wanted = wanted.where(
                or_(
                    ModelRow.name.icontains(word, autoescape=True),
                    ModelRow.model_id.icontains(word, autoescape=True),
                )
            )
        async with self._database.session() as session:
            rows = (await session.execute(wanted.order_by(ModelRow.name, ModelRow.ref))).all()
            facts = await self._facts(session, [model.ref for model, *_ in rows])
        return [
            _info(model, gateway, preset, facts[model.ref])
            for model, gateway, preset in rows
            if model.listed or model.named or _is_edited(facts[model.ref])
        ]

    async def get(self, ref: str) -> ModelInfo:
        async with self._database.session() as session:
            model = await self._require(session, ref)
            gateway = await session.get_one(GatewayRow, model.gateway_id)
            facts = await self._facts(session, [ref])
        return _info(model, gateway.name, gateway.preset, facts[ref])

    async def known(self, ref: str) -> KnownModel:
        """The same for the client, with everything it decides from."""
        async with self._database.session() as session:
            row = await self._require(session, ref)
            facts = await self._facts(session, [ref])
        return KnownModel(ref, row.gateway_id, row.model_id, row.name, row.enabled, facts[ref])

    async def edit(self, ref: str, edit: ModelEdit, by: Person) -> ModelInfo:
        """What a person says about a model. A field set to null goes back to what is known.

        This also adds a model that its gateway does not list.
        """
        if edit.wire not in (None, "chat", "responses", "messages"):
            raise Invalid('`wire` is "chat", "responses" or "messages".')
        if edit.context_tokens is not None and edit.context_tokens < 1:
            raise Invalid("The context needs at least one token.")
        given = {name: getattr(edit, name) for name in edit.model_fields_set}
        facts: dict[Field, Any] = {}
        for name, field in _PER_MILLION.items():
            if name in given:
                price = given[name]
                facts[field] = None if price is None else format(price / _MILLION, "f")
        facts |= {field: given[name] for name, field in _AS_IS.items() if name in given}
        async with self._database.session() as session:
            row = await self._add(session, ref)
            if edit.enabled is not None:
                row.enabled = edit.enabled
            if "working_tokens" in given:
                row.working_tokens = edit.working_tokens
            await self._note(session, ref, facts, Provenance.PERSON, by.name)
            await self._events.append(session, None, "gateway.changed", {"model": ref}, by.name)
        return await self.get(ref)

    async def learn(self, ref: str, facts: dict[Field, Any], note: str) -> None:
        """Remember what an error taught. It is believed for a week."""
        async with self._database.session() as session:
            await self._note(session, ref, facts, Provenance.LEARNED, note)

    async def forget_findings(self, ref: str) -> None:
        """What errors taught and what an earlier test found, so that a new test starts open."""
        found = (Provenance.LEARNED, Provenance.PROBE)
        async with self._database.session() as session:
            await session.execute(
                delete(ModelFactRow).where(
                    ModelFactRow.ref == ref, ModelFactRow.provenance.in_(found)
                )
            )

    async def record_probe(self, ref: str, facts: dict[Field, Any], notes: list[str]) -> ModelInfo:
        """The result of testing a model, which replaces that of any earlier test."""
        async with self._database.session() as session:
            row = await self._require(session, ref)
            row.probed_at, row.probe_notes = self._clock.now(), notes
            probed = (ModelFactRow.ref == ref, ModelFactRow.provenance == Provenance.PROBE)
            await session.execute(delete(ModelFactRow).where(*probed))
            await self._note(session, ref, facts, Provenance.PROBE, "")
            await self._events.append(session, None, "gateway.changed", {"model": ref})
        return await self.get(ref)

    async def ensure(self, session: AsyncSession, gateway_id: str, model_id: str) -> str:
        """Its reference, for a model that somebody named before the gateway listed it."""
        ref = f"{gateway_id}/{model_id}"
        await self._add(session, ref)
        return ref

    async def names(self, gateway_id: str) -> list[str]:
        """Of all models that this gateway was ever known to have."""
        wanted = select(ModelRow.model_id).where(ModelRow.gateway_id == gateway_id)
        async with self._database.session() as session:
            return list(await session.scalars(wanted))

    async def replace_list(
        self,
        session: AsyncSession,
        gateway_id: str,
        models: Sequence[ListedModel],
        extra: dict[str, dict[Field, Any]],
    ) -> None:
        """Take over what the gateway says now, and `extra` from the public price list.

        Nothing that a person entered or a test found is touched. Models that are gone stay known,
        because finished jobs mention them.
        """
        now = self._clock.now()
        known = await session.scalars(select(ModelRow).where(ModelRow.gateway_id == gateway_id))
        rows = {row.model_id: row for row in known}
        for row in rows.values():
            # Without any list, those that people named are all there is.
            row.listed = row.listed and not models
        for model in models:
            row = rows.get(model.id)
            if row is None:
                row = ModelRow(
                    ref=f"{gateway_id}/{model.id}",
                    gateway_id=gateway_id,
                    model_id=model.id,
                    name=model.name,
                    refreshed_at=now,
                )
                session.add(row)
            row.name, row.family, row.raw = model.name, model.family, model.raw
            row.listed, row.refreshed_at = True, now
        await session.flush()
        stated = (Provenance.GATEWAY, Provenance.CATALOG)
        await session.execute(
            delete(ModelFactRow).where(
                ModelFactRow.ref.startswith(f"{gateway_id}/", autoescape=True),
                ModelFactRow.provenance.in_(stated),
            )
        )
        facts = [(m.id, m.facts, Provenance.GATEWAY) for m in models]
        facts += [(model_id, more, Provenance.CATALOG) for model_id, more in extra.items()]
        values = [
            _row(f"{gateway_id}/{model_id}", field, value, provenance, "", now)
            for model_id, about, provenance in facts
            for field, value in about.items()
        ]
        for start in range(0, len(values), _BATCH):
            await session.execute(insert(ModelFactRow).values(values[start : start + _BATCH]))

    async def _add(self, session: AsyncSession, ref: str) -> ModelRow:
        row = await session.get(ModelRow, ref)
        if row is not None:
            row.named = row.named or not row.listed
            return row
        gateway_id, _, model_id = ref.partition("/")
        # Locked, because its list may be arriving, which adds models too.
        gateway = await session.get(GatewayRow, gateway_id, with_for_update=True)
        if not model_id or gateway is None:
            raise NotFound(f'There is no model "{ref}".')
        if row := await session.get(ModelRow, ref):
            return row
        row = ModelRow(
            ref=ref,
            gateway_id=gateway_id,
            model_id=model_id,
            name=model_id,
            family=family_of(model_id),
            named=True,
            refreshed_at=self._clock.now(),
        )
        session.add(row)
        await session.flush()
        return row

    async def _require(self, session: AsyncSession, ref: str) -> ModelRow:
        row = await session.get(ModelRow, ref)
        if row is None:
            raise NotFound(
                f'There is no model "{ref}". Its gateway may have been removed. Choose another '
                "model, or refresh the list under Models."
            )
        return row

    async def _facts(self, session: AsyncSession, refs: list[str]) -> dict[str, Facts]:
        rows: dict[str, list[ModelFactRow]] = {ref: [] for ref in refs}
        for start in range(0, len(refs), _BATCH):
            batch = refs[start : start + _BATCH]
            for row in await session.scalars(
                select(ModelFactRow).where(ModelFactRow.ref.in_(batch))
            ):
                rows[row.ref].append(row)
        now = self._clock.now()
        return {ref: Facts.believe(about, now) for ref, about in rows.items()}

    async def _note(
        self,
        session: AsyncSession,
        ref: str,
        facts: dict[Field, Any],
        provenance: Provenance,
        note: str,
    ) -> None:
        now = self._clock.now()
        for field, value in facts.items():
            own = (ModelFactRow.ref == ref, ModelFactRow.provenance == provenance)
            if value is None:
                await session.execute(delete(ModelFactRow).where(*own, ModelFactRow.field == field))
                continue
            row = _row(ref, field, value, provenance, note, now)
            keys = ("ref", "field", "provenance")
            await session.execute(
                insert(ModelFactRow)
                .values(row)
                .on_conflict_do_update(
                    index_elements=keys, set_={k: v for k, v in row.items() if k not in keys}
                )
            )


def _row(
    ref: str, field: Field, value: Any, provenance: Provenance, note: str, at: Any
) -> dict[str, Any]:
    return {
        "ref": ref,
        "field": field.value,
        "provenance": provenance,
        "value": value,
        "note": note[:500],
        "at": at,
    }


def _is_edited(facts: Facts) -> bool:
    return any(fact.provenance == Provenance.PERSON for fact in facts.known.values())


def _info(row: ModelRow, gateway_name: str, preset: str, facts: Facts) -> ModelInfo:
    prices = facts.prices()
    return ModelInfo(
        ref=row.ref,
        gateway_id=row.gateway_id,
        gateway_name=gateway_name,
        model_id=row.model_id,
        name=row.name,
        family=row.family,
        context_tokens=facts.get(Field.CONTEXT),
        working_tokens=row.working_tokens,
        max_output_tokens=facts.get(Field.MAX_OUTPUT),
        input_usd_per_million=_per_million(prices.input) if prices else None,
        output_usd_per_million=_per_million(prices.output) if prices else None,
        cached_usd_per_million=_per_million(prices.cached) if prices else None,
        price_provenance=facts.price_provenance(),
        context_provenance=facts.provenance(Field.CONTEXT),
        tools=facts.capability(Field.TOOLS),
        structured_output=facts.capability(Field.SCHEMA),
        vision=facts.capability(Field.VISION),
        reasoning=facts.capability(Field.REASONING),
        parallel_tools=facts.capability(Field.PARALLEL_TOOLS),
        profile=facts.profile(),
        profile_provenance=facts.provenance(Field.PROFILE),
        makes_pages=facts.makes_pages(),
        makes_pages_provenance=facts.provenance(Field.PAGES),
        wire=facts.get(Field.WIRE) or preset_named(preset).wire_of(row.model_id),
        wire_provenance=facts.provenance(Field.WIRE),
        probed_at=row.probed_at,
        probe_notes=row.probe_notes,
        enabled=row.enabled,
    )


def _per_million(price: Decimal | None) -> Decimal | None:
    return None if price is None else (price * _MILLION).normalize()
