from datetime import timedelta
from decimal import Decimal
from typing import Any

import httpx2
from sqlalchemy import select

from dobby.contract import CostBasis, GatewayWrite, Profile, Provenance, SpendPurpose
from dobby.gateway.facts import Field
from dobby.gateway.gateways import Gateways
from dobby.gateway.receipts import Receipts
from dobby.gateway.transport import Transport
from dobby.services import Services
from dobby.store.tables import JobRow, SpendEntryRow
from tests.support.clock import FakeClock


async def test_a_capable_model_passes_and_is_paid_for(services: Services, gateway_id: str) -> None:
    model = await services.probe.run(f"{gateway_id}/mock/plain")
    assert model.tools.value is True
    assert model.tools.provenance == Provenance.PROBE
    assert model.parallel_tools.value is True
    assert model.structured_output.value is True
    assert model.vision.value is True
    assert (model.profile, model.probed_at) == (Profile.LEAN, services.clock.now())
    async with services.database.session() as session:
        entries = (await session.scalars(select(SpendEntryRow))).all()
    assert {entry.purpose for entry in entries} <= {SpendPurpose.PROBE, SpendPurpose.RETRY}
    assert all(entry.settled and entry.job_id is None for entry in entries)
    assert len(entries) == 5


async def test_a_new_test_is_not_held_back_by_what_the_last_one_found(
    services: Services, gateway_id: str
) -> None:
    """A model that failed once, perhaps while its server was being set up, can pass later."""
    ref = f"{gateway_id}/mock/plain"
    failed = {Field.TOOLS: False, Field.SCHEMA: False, Field.PROFILE: Profile.GUIDED}
    await services.models.record_probe(ref, failed, ["It used no tool."])
    assert (await services.models.get(ref)).tools.value is False
    model = await services.probe.run(ref)
    assert (model.tools.value, model.structured_output.value) == (True, True)
    assert model.profile == Profile.LEAN


async def test_a_model_without_tools_gets_more_guidance(
    services: Services, gateway_id: str
) -> None:
    model = await services.probe.run(f"{gateway_id}/odd/text-tools")
    assert model.tools.value is False
    assert (model.tools.said, model.tools.said_by) == (True, Provenance.GATEWAY)
    assert model.profile == Profile.GUIDED
    assert any("described in the text" in note for note in model.probe_notes)


async def test_a_claim_that_is_not_kept_is_corrected(services: Services, gateway_id: str) -> None:
    model = await services.probe.run(f"{gateway_id}/mock/no-schema")
    assert model.structured_output.value is False
    again = await services.probe.run(f"{gateway_id}/mock/no-schema")
    assert again.probe_notes == model.probe_notes  # lessons were forgotten first


async def test_a_gateway_that_fails_is_a_finding(services: Services, gateway_id: str) -> None:
    model = await services.probe.run(f"{gateway_id}/mock/unauthorized-client")
    [note] = model.probe_notes
    assert "Ask Mock to admit Dobby" in note
    assert model.tools.provenance != Provenance.PROBE


async def test_a_model_without_a_price_can_be_tested_and_its_cost_stays_unknown(
    services: Services, gateway_id: str
) -> None:
    model = await services.probe.run(f"{gateway_id}/mock/unpriced")
    assert model.tools.value is True
    async with services.database.session() as session:
        entries = (await session.scalars(select(SpendEntryRow))).all()
    assert {(entry.actual_usd, entry.basis) for entry in entries} == {(None, CostBasis.UNKNOWN)}


async def test_the_real_cost_of_a_broken_answer_is_asked_for_later(
    services: Services, job: JobRow, clock: FakeClock
) -> None:
    asked: list[str] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        asked.append(str(request.url))
        data: dict[str, Any] = {"total_cost": 0.0021, "provider_name": "P", "tokens_prompt": 10}
        return httpx2.Response(200, json={"data": data})

    transport = Transport(httpx2.AsyncClient(transport=httpx2.MockTransport(respond)))
    parts = (services.database, services.events, clock, services.credentials, transport)
    gateways = Gateways(*parts, services.models)
    receipts = Receipts(services.database, transport, gateways, services.budget, clock)
    write = GatewayWrite(
        name="Router",
        preset="openrouter",
        base_url="https://openrouter.ai/api/v1",
        api_key="k" * 20,
    )
    async with services.database.session() as session:
        gateway_id = await gateways.insert(session, write, "Owner")
        plain = write.model_copy(update={"name": "Plain", "preset": "custom"})
        silent_id = await gateways.insert(session, plain, "Owner")
        # Entries of a gateway that never says must not take the turn of those that can be asked.
        session.add_all(
            SpendEntryRow(
                job_id=job.id,
                purpose=SpendPurpose.WORK,
                model=f"{silent_id}/a/b",
                reserved_usd=Decimal("0.05"),
                actual_usd=Decimal("0.05"),
                basis=CostBasis.UNKNOWN,
                settled=True,
                generation_id=f"silent {number}",
                day=clock.now().date(),
                at=clock.now(),
            )
            for number in range(60)
        )
        for number, age in enumerate((1, 300)):
            entry = SpendEntryRow(
                job_id=job.id,
                purpose=SpendPurpose.WORK,
                model=f"{gateway_id}/a/b",
                reserved_usd=Decimal("0.05"),
                actual_usd=Decimal("0.05"),
                basis=CostBasis.UNKNOWN,
                settled=True,
                generation_id=f"gen {number}",
                day=clock.now().date(),
                at=clock.now() - timedelta(minutes=age),
            )
            session.add(entry)
    assert await receipts.collect() == 1
    assert asked == ["https://openrouter.ai/api/v1/generation?id=gen%200"]
    entries = await services.budget.entries(job.id)
    corrected = [entry for entry in entries if entry.basis == CostBasis.REPORTED]
    assert [entry.actual_usd for entry in corrected] == [Decimal("0.0021")]
    await transport.close()
