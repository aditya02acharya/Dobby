"""A ledger with one executor that the test controls."""

import asyncio
from dataclasses import dataclass, field
from typing import Any

import pytest

from dobby.actions.executors import (
    CANNOT_TELL,
    Executors,
    Order,
    Prepared,
    Verification,
)
from dobby.actions.ledger import Actions
from dobby.actions.policy import Policy
from dobby.contract import Permission, Person, Role, Verb
from dobby.services import Services
from dobby.store.tables import ActionRow, JobGrantRow, JobRow, PersonRow
from tests.support.rows import MOMENT, job_row


@dataclass
class Parcel:
    """An executor whose effect is an entry in `sent`."""

    tool: str = "parcel"
    definition: str = "v1"
    receipt: str = "Signed for by Ann"
    sent: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    error: Exception | None = None
    found: Verification = CANNOT_TELL
    began: asyncio.Event = field(default_factory=asyncio.Event)
    may_finish: asyncio.Event | None = None

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:
        return Prepared(
            payload=request,
            verb=Verb(request.get("verb", "share")),
            title=f"Parcel to {request['to']}",
            destination=request["to"],
            preview=request.get("content", "Hello"),
            definition=self.definition,
        )

    async def objection(self, order: Order) -> str | None:
        return None if order.definition == self.definition else "What a parcel is has changed."

    async def execute(self, order: Order) -> str:
        self.began.set()
        if self.may_finish is not None:
            await self.may_finish.wait()
        self.sent.append((order.action_id, order.payload))
        if self.error:
            raise self.error
        return self.receipt

    async def verify(self, order: Order) -> Verification:
        return self.found


@pytest.fixture
def parcel() -> Parcel:
    return Parcel()


@pytest.fixture
def policy(services: Services) -> Policy:
    return Policy(services.database, services.preferences)


@pytest.fixture
def actions(services: Services, policy: Policy, parcel: Parcel) -> Actions:
    return new_ledger(services, policy, parcel)


def new_ledger(services: Services, policy: Policy, parcel: Parcel) -> Actions:
    """What another worker process would have."""
    executors = Executors.of([parcel])
    return Actions(services.database, services.events, services.clock, policy, executors)


@pytest.fixture
async def ann(services: Services) -> Person:
    """May approve the actions of the job, and nothing else."""
    async with services.database.session() as session:
        row = PersonRow(id="ann", name="Ann", role=Role.APPROVER, created_at=MOMENT)
        session.add(row)
        return Person.model_validate(row)


@pytest.fixture
async def job(services: Services, ann: Person) -> str:
    async with services.database.session() as session:
        row = job_row()
        session.add_all([row, JobGrantRow(job_id=row.id, person_id=ann.id, can_approve=True)])
    return row.id


async def permit(services: Services, **verbs: Permission) -> None:
    """Change what the organisation permits."""
    settings = await services.preferences.get()
    settings.organisation.permissions |= {Verb(verb): value for verb, value in verbs.items()}
    await services.preferences.put(settings, "Owner")


async def change(services: Services, row: type, key: str, **values: Any) -> None:
    async with services.database.session() as session:
        found = await session.get_one(row, key)
        for name, value in values.items():
            setattr(found, name, value)


async def set_job(services: Services, job_id: str, **values: Any) -> None:
    await change(services, JobRow, job_id, **values)


async def set_action(services: Services, action_id: str, **values: Any) -> None:
    await change(services, ActionRow, action_id, **values)
