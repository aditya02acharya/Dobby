from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import SecretStr

from dobby.contract import Limits
from dobby.core.canonical import canonical_json, fingerprint, to_json


def test_key_order_does_not_change_the_fingerprint():
    assert fingerprint({"to": "ann", "amount": 1}) == fingerprint({"amount": 1, "to": "ann"})


def test_any_change_in_value_changes_the_fingerprint():
    assert fingerprint({"amount": "100"}) != fingerprint({"amount": "1000"})
    assert fingerprint({"amount": 1}) != fingerprint({"amount": "1"})


def test_canonical_form_is_compact_sorted_utf8():
    assert canonical_json({"b": "é", "a": [1, None]}) == '{"a":[1,null],"b":"é"}'.encode()


def test_money_and_time_keep_their_exact_value():
    value = {"usd": Decimal("0.00000015"), "at": datetime(2026, 1, 2, tzinfo=UTC)}
    assert to_json(value) == '{"usd":"0.00000015","at":"2026-01-02T00:00:00+00:00"}'


def test_contract_models_are_written_as_the_api_writes_them():
    assert '"budget_usd":"5"' in to_json(Limits(budget_usd=Decimal(5)))


@pytest.mark.parametrize("value", [float("nan"), float("inf"), object(), SecretStr("key")])
def test_what_has_no_exact_json_form_is_refused(value: object):
    with pytest.raises((TypeError, ValueError)):
        canonical_json({"value": value})
