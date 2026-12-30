from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from dobby.contract import Limits, OrganisationPolicy, Permission, Verb
from dobby.core.errors import Invalid
from dobby.jobs.limits import as_stated, require_allowed, with_change
from tests.support.rows import MOMENT


def policy(**changes: Any) -> OrganisationPolicy:
    values: dict[str, Any] = {"max_day_usd": None, "permissions": {}}
    return OrganisationPolicy(**values | changes)


def test_only_what_a_person_said_is_kept():
    assert as_stated(None) == {}
    assert as_stated(Limits(budget_usd=Decimal(3), allowed_domains=[])) == {"budget_usd": "3"}


def test_a_change_touches_only_the_fields_it_names():
    before = {"budget_usd": "3", "working_minutes": 20}
    assert with_change(before, Limits(working_minutes=40)) == {
        "budget_usd": "3",
        "working_minutes": 40,
    }


def test_setting_a_limit_to_nothing_restores_the_default():
    assert with_change({"budget_usd": "3"}, Limits(budget_usd=None)) == {}


def test_permissions_change_one_by_one():
    before = {"permissions": {"share": "deny", "publish": "ask"}}
    change = Limits(permissions={Verb.SHARE: Permission.ASK})
    after = with_change(before, change)
    assert after == {"permissions": {"share": "ask", "publish": "ask"}}


def test_everything_that_is_too_wide_is_named_at_once():
    organisation = policy(
        max_job_usd=Decimal(10),
        allowed_models=["gtw/one"],
        permissions={Verb.SHARE: Permission.DENY},
    )
    wanted = Limits(
        budget_usd=Decimal(25),
        allowed_models=["gtw/one", "gtw/two"],
        permissions={Verb.SHARE: Permission.ASK},
        deadline_at=MOMENT - timedelta(hours=1),
    )
    with pytest.raises(Invalid) as refused:
        require_allowed(wanted, organisation, MOMENT)
    fields = {problem["field"] for problem in refused.value.detail["problems"]}
    assert fields == {"budget_usd", "allowed_models", "permissions.share", "deadline_at"}
    assert "at most $10" in refused.value.message


def test_limits_within_those_of_the_organisation_are_accepted():
    organisation = policy(max_job_usd=Decimal(10), allowed_domains=["example.com"])
    wanted = Limits(budget_usd=Decimal(10), allowed_domains=["docs.example.com"])
    require_allowed(wanted, organisation, MOMENT)
    require_allowed(Limits(), organisation, MOMENT)


def test_permissions_set_to_nothing_follow_the_defaults_again():
    before = {"budget_usd": "3", "permissions": {"share": "deny"}}
    assert with_change(before, Limits(permissions={})) == {"budget_usd": "3"}
