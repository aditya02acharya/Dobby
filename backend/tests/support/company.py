"""People with different roles, a model they can use, and jobs in any state."""

from typing import Any

import httpx2
import pytest

from dobby.contract import Person, PersonWrite, Provenance, Role, Settings
from dobby.services import Services
from dobby.store.tables import GatewayRow, JobRow, ModelFactRow, ModelRow, PersonRow
from tests.support.rows import MOMENT, job_row
from tests.support.sign_in import use_session

MODEL = "gtw_a/first"
OTHER_MODEL = "gtw_b/second"


@pytest.fixture
async def owner(services: Services) -> Person:
    [first] = await services.people.everyone()
    return first


@pytest.fixture
async def people(services: Services, owner: Person) -> dict[str, Person]:
    """Ann asks for things, Vic only reads, Pat and Pia approve, and Max is another member."""
    wanted = {
        "Ann": Role.MEMBER,
        "Max": Role.MEMBER,
        "Vic": Role.VIEWER,
        "Pat": Role.APPROVER,
        "Pia": Role.APPROVER,
    }
    added = {}
    for name, role in wanted.items():
        write = PersonWrite(name=name, role=role)
        added[name] = await services.people.add(write, owner)
    return {"Olga": owner} | added


@pytest.fixture
async def model(services: Services, owner: Person) -> str:
    """Two gateways with a model each. The first model is the default."""
    prices = {MODEL: ("0.000001", "0.000005"), OTHER_MODEL: ("0.00001", "0.00005")}
    async with services.database.session() as session:
        for ref, (price_in, price_out) in prices.items():
            gateway_id, _, model_id = ref.partition("/")
            name = {"gtw_a": "Gateway A", "gtw_b": "Gateway B"}[gateway_id]
            session.add(
                GatewayRow(
                    id=gateway_id,
                    name=name,
                    preset="custom",
                    base_url="http://gateway.invalid",
                    status="ok",
                    created_at=MOMENT,
                )
            )
            await session.flush()
            row = ModelRow(
                ref=ref,
                gateway_id=gateway_id,
                model_id=model_id,
                name=model_id.title(),
                refreshed_at=MOMENT,
            )
            session.add(row)
            await session.flush()
            facts: dict[str, Any] = {"input_usd": price_in, "output_usd": price_out, "tools": True}
            session.add_all(
                ModelFactRow(
                    ref=ref, field=field, provenance=Provenance.GATEWAY, value=value, at=MOMENT
                )
                for field, value in facts.items()
            )
    await configure(services, owner, default_model=MODEL)
    return MODEL


async def configure(services: Services, by: Person, **changes: Any) -> Settings:
    settings = await services.preferences.get()
    for name, value in changes.pop("organisation", {}).items():
        setattr(settings.organisation, name, value)
    for name, value in changes.items():
        setattr(settings, name, value)
    return await services.preferences.put(settings, by.name)


async def add_job(services: Services, person: Person, **changes: Any) -> JobRow:
    """A job as it stands in some moment of its life, without anything having run."""
    now = services.clock.now()
    values = {
        "requested_by": person.name,
        "requested_by_id": person.id,
        "model": MODEL,
        "created_at": now,
        "updated_at": now,
        "clock_since": now,
    }
    async with services.database.session() as session:
        row = job_row(**values | changes)
        session.add(row)
    return row


async def read_job(services: Services, job_id: str) -> JobRow:
    async with services.database.session() as session:
        return await session.get_one(JobRow, job_id)


async def become(services: Services, client: httpx2.AsyncClient, person: Person) -> None:
    """Send the next requests as this person."""
    use_session(client, await services.sessions.start(person.id))


async def need_sign_in(services: Services, owner: Person) -> None:
    """Without any passcode everybody is the owner, so roles would not matter."""
    async with services.database.session() as session:
        row = await session.get_one(PersonRow, owner.id)
        row.passcode_hash = "not used"
