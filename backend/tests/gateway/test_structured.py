from collections.abc import Awaitable, Callable

import pytest
from pydantic import BaseModel

from dobby.contract import SpendEntry
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.plan import Rung
from dobby.services import Services

from .conftest import MakeCall

type Ledger = Callable[[], Awaitable[list[SpendEntry]]]


class Book(BaseModel):
    title: str
    pages: int


@pytest.mark.parametrize(
    ("model", "rung"), [("mock/plain", Rung.STRICT), ("mock/needs-responses", Rung.STRICT)]
)
async def test_a_schema_gives_the_shape_at_once(
    services: Services, make_call: MakeCall, ledger: Ledger, model: str, rung: Rung
) -> None:
    answer = await services.model_client.structured_answer(make_call(model), Book)
    assert (answer.rung, answer.repaired) == (rung, False)
    assert isinstance(answer.value, Book)
    assert len(await ledger()) == 1


async def test_without_schemas_the_next_way_is_taken_and_remembered(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    for _ in range(2):
        answer = await services.model_client.structured_answer(make_call("mock/no-schema"), Book)
        assert answer.rung not in (Rung.STRICT, Rung.LOOSE)
    entries = await ledger()
    assert entries[-1].actual_usd != 0
    first_time = len(entries) - 1
    await services.model_client.structured(make_call("mock/no-schema"), Book)
    assert len(await ledger()) == first_time + 2  # one call and no detours


async def test_words_instead_of_json_are_repaired_once(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    call = make_call("odd/ignores-schema")
    answer = await services.model_client.structured_answer(call, Book)
    assert answer.value == Book(title="Moby-Dick", pages=635)
    assert answer.repaired
    assert len(await ledger()) == 2
    # It said yes to a schema and ignored it, so it is not asked that way again.
    assert (await services.models.get(call.model_ref)).structured_output.value is False


async def test_a_second_wrong_answer_is_an_error_with_the_reason(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    with pytest.raises(InvalidAnswer, match="pages") as error:
        await services.model_client.structured(make_call("odd/wrong-twice"), Book)
    assert error.value.reason == "invalid"
    assert "many" in error.value.text
    assert len(await ledger()) == 2


async def test_a_cut_off_answer_gets_more_room(services: Services, make_call: MakeCall) -> None:
    call = make_call("odd/cut-off", max_output=1_500)
    assert await services.model_client.structured(call, Book) == Book(title="Moby-Dick", pages=635)


async def test_a_filtered_answer_is_not_asked_for_again(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    with pytest.raises(InvalidAnswer) as error:
        await services.model_client.structured(make_call("odd/refusal"), Book)
    assert error.value.reason == "content_filter"
    assert len(await ledger()) == 1
