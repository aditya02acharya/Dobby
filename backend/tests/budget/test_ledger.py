import asyncio
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from dobby.actions.policy import Policy
from dobby.budget.errors import BudgetExceeded, PriceUnknown
from dobby.budget.ledger import Budget, Estimate
from dobby.budget.prices import Prices
from dobby.budget.rounds import open_round
from dobby.contract import CostBasis, RoundStatus, SpendPurpose
from dobby.gateway.types import ModelCall, Usage
from dobby.services import Services
from dobby.store.tables import DayBudgetRow, JobBudgetRow, JobRow, RoundRow
from tests.support.clock import FakeClock
from tests.support.rows import job_row

DOLLAR_PER_1000 = Prices(input=Decimal("0.001"), output=Decimal("0.001"))


@pytest.fixture
def budget(services: Services) -> Budget:
    policy = Policy(services.database, services.preferences)
    return Budget(services.database, services.events, services.clock, services.preferences, policy)


async def add_job(services: Services, **limits: Any) -> str:
    async with services.database.session() as session:
        job = job_row(limits=limits)
        session.add(job)
    return job.id


def call(job_id: str | None, purpose: SpendPurpose = SpendPurpose.WORK) -> ModelCall:
    return ModelCall(model_ref="g/m", messages=[], purpose=purpose, prompts=(), job_id=job_id)


def dollars(amount: float) -> Estimate:
    return Estimate(int(amount * 1000), 0, DOLLAR_PER_1000)


def cost(amount: str) -> Usage:
    return Usage(cost_usd=Decimal(amount), reported=True)


async def day_row(services: Services) -> DayBudgetRow:
    async with services.database.session() as session:
        row = await session.get(DayBudgetRow, services.clock.now().date())
    assert row is not None
    return row


async def test_a_reservation_is_replaced_by_what_the_gateway_reported(
    services: Services, budget: Budget
) -> None:
    job = await add_job(services, budget_usd="10")
    reservation = await budget.reserve(call(job), dollars(2))
    summary = await budget.summary(job)
    assert (summary.spent_usd, summary.reserved_usd) == (0, 2)

    await budget.settle(reservation, cost("0.5"))

    summary = await budget.summary(job)
    assert (summary.spent_usd, summary.reserved_usd, summary.limit_usd) == (Decimal("0.5"), 0, 10)
    assert summary.by_purpose == {SpendPurpose.WORK: Decimal("0.5")}
    [entry] = await budget.entries(job)
    assert entry.basis == CostBasis.REPORTED
    day = await day_row(services)
    assert (day.spent_usd, day.reserved_usd) == (Decimal("0.5"), 0)


async def test_parallel_calls_cannot_together_pass_the_budget(
    services: Services, budget: Budget
) -> None:
    job = await add_job(services, budget_usd="10")
    results = await asyncio.gather(
        *(budget.reserve(call(job), dollars(1)) for _ in range(20)), return_exceptions=True
    )
    refused = [result for result in results if isinstance(result, BudgetExceeded)]
    assert len(refused) == 12  # $10 less the 15 % kept for checks leaves room for eight
    assert (await budget.summary(job)).reserved_usd == 8


async def test_checks_can_still_run_when_work_has_used_its_share(
    services: Services, budget: Budget
) -> None:
    job = await add_job(services, budget_usd="10")
    await budget.settle(await budget.reserve(call(job), dollars(8.5)), cost("8.5"))
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job), dollars(0.1))
    assert (error.value.scope, error.value.available) == ("job", 0)
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job, SpendPurpose.REVIEW), dollars(1.6))
    assert error.value.available == Decimal("1.5")
    await budget.reserve(call(job, SpendPurpose.REVIEW), dollars(1.4), retry=True)


async def test_a_refusal_tells_whether_waiting_could_help(
    services: Services, budget: Budget
) -> None:
    job = await add_job(services, budget_usd="10")
    first = await budget.reserve(call(job), dollars(8))
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job), dollars(5))
    assert error.value.may_pass
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job), dollars(9))
    assert not error.value.may_pass  # not even with nothing else under way
    await budget.settle(first, cost("8"))
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job), dollars(5))
    assert not error.value.may_pass


async def test_the_limit_for_the_day_covers_all_jobs(services: Services, budget: Budget) -> None:
    settings = await services.preferences.get()
    settings.organisation.max_day_usd = Decimal(3)
    await services.preferences.put(settings, "Owner")
    first, second = await add_job(services), await add_job(services)
    await budget.reserve(call(first), dollars(2))
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(second), dollars(2))
    assert (error.value.scope, error.value.available) == ("day", 1)
    assert (await budget.summary(second)).reserved_usd == 0  # nothing stays held for the job


async def test_the_day_is_the_organisations_own(
    services: Services, budget: Budget, clock: FakeClock
) -> None:
    settings = await services.preferences.get()
    settings.timezone = "Pacific/Auckland"
    await services.preferences.put(settings, "Owner")
    clock.advance(4 * 3600)  # 13:00 UTC on 30 December is already the 31st there
    reservation = await budget.reserve(call(await add_job(services)), dollars(1))
    assert reservation.day.day == 31


async def test_a_budget_that_is_not_firm_may_be_passed_but_not_the_organisations(
    services: Services, budget: Budget
) -> None:
    settings = await services.preferences.get()
    settings.defaults.budget_firm = False
    settings.organisation.max_job_usd = Decimal(20)
    await services.preferences.put(settings, "Owner")
    job = await add_job(services, budget_usd="1", budget_firm=False)
    await budget.reserve(call(job), dollars(15))
    with pytest.raises(BudgetExceeded):
        await budget.reserve(call(job), dollars(5))


async def test_an_unknown_price_needs_consent_under_a_limit(
    services: Services, budget: Budget
) -> None:
    unpriced = Estimate(1000, 1000, None)
    with pytest.raises(PriceUnknown):
        await budget.reserve(call(await add_job(services)), unpriced)

    job = await add_job(services, budget_usd="1", allow_unknown_price=True)
    await budget.settle(await budget.reserve(call(job), unpriced), Usage(reported=True))
    summary = await budget.summary(job)
    assert (summary.spent_usd, summary.unknown_calls) == (0, 1)
    [entry] = await budget.entries(job)
    assert entry.actual_usd is None  # not zero

    # Costs that are reported after all do count against the limit.
    await budget.settle(await budget.reserve(call(job), unpriced), cost("0.9"))
    with pytest.raises(BudgetExceeded):
        await budget.reserve(call(job), unpriced)


async def test_a_free_model_can_be_used_when_the_money_is_gone(
    services: Services, budget: Budget
) -> None:
    job = await add_job(services, budget_usd="1")
    await budget.settle(await budget.reserve(call(job), dollars(0.8)), cost("1.2"))
    free = Estimate(1000, 1000, Prices(input=Decimal(0), output=Decimal(0)))
    await budget.settle(await budget.reserve(call(job), free), Usage(reported=True))


@pytest.mark.parametrize(
    ("usage", "spent", "basis"),
    [
        (Usage(input_tokens=300, output_tokens=100, reported=True), "0.4", CostBasis.COMPUTED),
        (
            Usage(input_tokens=300, reported=True, cost_usd=Decimal(0)),
            "0.3",
            CostBasis.COMPUTED,  # zero for a model with a price is a gateway without a price list
        ),
        (Usage(), "2", CostBasis.UNKNOWN),  # the most it can have cost
    ],
)
async def test_what_a_call_cost_when_the_gateway_does_not_say(
    services: Services, budget: Budget, usage: Usage, spent: str, basis: CostBasis
) -> None:
    job = await add_job(services)
    await budget.settle(await budget.reserve(call(job), dollars(2)), usage)
    [entry] = await budget.entries(job)
    assert (entry.actual_usd, entry.basis) == (Decimal(spent), basis)
    assert (await budget.summary(job)).unknown_calls == (basis == CostBasis.UNKNOWN)


async def test_a_released_reservation_costs_nothing(services: Services, budget: Budget) -> None:
    job = await add_job(services)
    await budget.release(await budget.reserve(call(job), dollars(2)))
    summary = await budget.summary(job)
    assert (summary.spent_usd, summary.reserved_usd, summary.unknown_calls) == (0, 0, 0)


async def test_settling_twice_counts_once(services: Services, budget: Budget) -> None:
    job = await add_job(services)
    reservation = await budget.reserve(call(job), dollars(2))
    await asyncio.gather(*(budget.settle(reservation, cost("1")) for _ in range(5)))
    await budget.release(reservation)
    assert (await budget.summary(job)).spent_usd == 1
    assert (await day_row(services)).spent_usd == 1


async def test_reservations_of_a_crashed_worker_count_in_full_until_corrected(
    services: Services, budget: Budget, clock: FakeClock
) -> None:
    crashed, other = await add_job(services), await add_job(services)
    lost = await budget.reserve(call(crashed), dollars(2))
    await budget.reserve(call(other), dollars(1))

    assert await budget.recover(crashed) == 1
    summary = await budget.summary(crashed)
    assert (summary.spent_usd, summary.reserved_usd, summary.unknown_calls) == (2, 0, 1)

    assert await budget.recover() == 0  # the other call may still be running
    clock.advance(3601)
    assert await budget.recover() == 1

    await budget.settle(lost, cost("0.25"))  # its worker was only slow
    summary = await budget.summary(crashed)
    assert (summary.spent_usd, summary.unknown_calls) == (Decimal("0.25"), 0)
    async with services.database.session() as session:
        row = await session.get(JobBudgetRow, crashed)
    assert row is not None
    assert (row.spent_usd, row.reserved_usd, row.unknown_calls) == (Decimal("0.25"), 0, 0)
    assert (await day_row(services)).spent_usd == Decimal("1.25")


async def test_deleting_a_job_keeps_the_day_right(services: Services, budget: Budget) -> None:
    job = await add_job(services)
    reservation = await budget.reserve(call(job), dollars(2))
    async with services.database.session() as session:
        await session.delete(await session.get(JobRow, job))
    await budget.settle(reservation, cost("0.5"))
    day = await day_row(services)
    assert (day.spent_usd, day.reserved_usd) == (Decimal("0.5"), 0)


@pytest.mark.parametrize("worker_lives", [True, False])
async def test_a_call_that_was_open_when_its_job_was_deleted_lets_go_of_the_day(
    services: Services, budget: Budget, clock: FakeClock, worker_lives: bool
) -> None:
    """Its worker holds the job, so nothing is settled at once. It may have crashed."""
    owner = (await services.people.everyone())[0]
    async with services.database.session() as session:
        job = job_row(lease_owner="worker", lease_until=clock.now() + timedelta(minutes=1))
        session.add(job)
    reservation = await budget.reserve(call(job.id), dollars(2))
    await services.jobs.delete(job.id, owner)
    assert (await day_row(services)).reserved_usd == 2
    if worker_lives:
        await budget.settle(reservation, cost("0.5"))
        spent = Decimal("0.5")
    else:
        clock.advance(3601)
        assert await budget.recover() == 1
        spent = Decimal(2)  # nobody knows what it cost, so all of it counts
    day = await day_row(services)
    assert (day.spent_usd, day.reserved_usd) == (spent, 0)
    assert await budget.recover() == 0


async def test_a_probe_needs_no_job(services: Services, budget: Budget) -> None:
    unpriced = Estimate(1000, 1000, None)
    reservation = await budget.reserve(call(None, SpendPurpose.PROBE), unpriced)
    await budget.settle(reservation, cost("0.01"))
    assert (await day_row(services)).spent_usd == Decimal("0.01")
    with pytest.raises(PriceUnknown):
        await budget.reserve(call(None, SpendPurpose.LEARNING), unpriced)


async def test_spending_is_an_event_of_the_job(services: Services, budget: Budget) -> None:
    job = await add_job(services)
    await budget.settle(await budget.reserve(call(job), dollars(2)), cost("0.5"))
    [event] = await services.events.read(job_id=job)
    assert (event.type, event.data["usd"], event.data["basis"]) == ("spend", "0.5", "reported")


# --- Rounds ------------------------------------------------------------------------------------


async def open_next(services: Services, job: str) -> None:
    async with services.database.session() as session:
        await open_round(session, job, services.clock.now())


async def test_each_round_has_the_whole_budget_and_checks_keep_their_part(
    services: Services, budget: Budget, clock: FakeClock
) -> None:
    job = await add_job(services, budget_usd="10")
    await budget.settle(await budget.reserve(call(job), dollars(8.5)), cost("8.5"))
    clock.advance(60)
    await open_next(services, job)
    summary = await budget.summary(job)
    assert (summary.spent_usd, summary.round_usd, summary.limit_usd) == (Decimal("8.5"), 0, 10)
    await budget.settle(await budget.reserve(call(job), dollars(8.5)), cost("8.5"))
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job), dollars(0.1))
    assert error.value.available == 0
    assert (await budget.summary(job)).round_usd == Decimal("8.5")


async def test_a_cost_that_is_corrected_later_belongs_to_the_round_of_its_call(
    services: Services, budget: Budget, clock: FakeClock
) -> None:
    job = await add_job(services, budget_usd="10")
    now = services.clock.now()
    async with services.database.session() as session:
        session.add(RoundRow(job_id=job, number=1, by="Ann", opened_at=now, model="g/m"))
    clock.advance(60)
    unknown = await budget.reserve(call(job), dollars(2))
    await budget.settle(unknown, Usage())
    clock.advance(60)
    async with services.database.session() as session:
        first = await session.get_one(RoundRow, (job, 1))
        first.status, first.spent_usd = RoundStatus.DONE, Decimal(2)
        session.add(
            RoundRow(job_id=job, number=2, by="Ann", opened_at=services.clock.now(), model="g/m")
        )
    await open_next(services, job)
    clock.advance(3600)

    await budget.correct(unknown.id, cost("0.7"))

    summary = await budget.summary(job)
    assert (summary.spent_usd, summary.round_usd) == (Decimal("0.7"), 0)
    await budget.reserve(call(job), dollars(8.5))  # as much as before the correction
    async with services.database.session() as session:
        assert (await session.get_one(RoundRow, (job, 1))).spent_usd == Decimal("0.7")
        assert (await session.get_one(RoundRow, (job, 2))).spent_usd == 0


async def test_what_is_kept_for_closing_is_there_for_closing_and_checks_only(
    services: Services, budget: Budget
) -> None:
    job = await add_job(services, budget_usd="10")
    assert await budget.work_cap(job) == Decimal("8.5")
    async with services.database.session() as session:
        await budget.keep_for_closing(session, job, Decimal("0.5"))
    with pytest.raises(BudgetExceeded) as error:
        await budget.reserve(call(job), dollars(8.1))
    assert error.value.available == 8
    await budget.reserve(call(job), dollars(8))
    closing = await budget.reserve(call(job, SpendPurpose.CLOSING), dollars(0.5))
    await budget.release(closing)
    await budget.reserve(call(job, SpendPurpose.REVIEW), dollars(2))


async def test_without_a_limit_nothing_is_kept(services: Services, budget: Budget) -> None:
    settings = await services.preferences.get()
    settings.organisation.max_job_usd = settings.organisation.max_day_usd = None
    await services.preferences.put(settings, "Owner")
    job = await add_job(services, budget_usd="10", budget_firm=False)
    assert await budget.work_cap(job) is None
    async with services.database.session() as session:
        await budget.keep_for_closing(session, job, Decimal(5))
    await budget.reserve(call(job), dollars(1_000))
