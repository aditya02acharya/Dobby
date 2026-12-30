from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from dobby.actions.limits import (
    NO_MODEL,
    Layer,
    brief_layer,
    default_layer,
    narrow,
    organisation_layer,
)
from dobby.actions.policy import Policy, permission
from dobby.contract import (
    ClauseOrigin,
    EffectiveLimits,
    Limits,
    OrganisationPolicy,
    Permission,
    SourceMode,
    Verb,
)
from dobby.core.errors import Invalid
from dobby.store.tables import ClauseRow
from tests.support.rows import job_row

SOON = datetime(2027, 1, 4, tzinfo=UTC)
LATER = SOON + timedelta(days=3)


def combine(
    organisation: dict[str, Any] | None = None,
    defaults: dict[str, Any] | None = None,
    job: dict[str, Any] | None = None,
    *brief: tuple[str, Any],
) -> EffectiveLimits:
    outer = {"max_job_usd": None, "max_day_usd": None, "permissions": {}} | (organisation or {})
    wanted = Limits.model_validate(job or {})
    return narrow(
        [
            organisation_layer(OrganisationPolicy.model_validate(outer)),
            default_layer(Limits.model_validate(defaults or {}), wanted),
            Layer("job", wanted),
            *(brief_layer(field, value, f"cls_{field}") for field, value in brief),
        ]
    )


def source(limits: EffectiveLimits, field: str) -> list[str]:
    return [entry.layer for entry in limits.sources if entry.field == field]


@pytest.mark.parametrize(
    ("field", "wide", "tight"),
    [
        ("budget_usd", Decimal(9), Decimal(2)),
        ("deadline_at", LATER, SOON),
        ("working_minutes", 60, 5),
        ("as_of", LATER, SOON),
        ("freshness_days", 365, 7),
        ("source_mode", SourceMode.OPEN, SourceMode.SUPPLIED_ONLY),
        ("model_locked", False, True),
        ("budget_firm", False, True),
        ("allow_unknown_price", True, False),
        ("require_no_training", False, True),
    ],
)
def test_a_line_of_the_brief_can_tighten_but_not_loosen(field, wide, tight):
    tightened = combine(None, {}, {field: wide}, (field, tight))
    assert getattr(tightened, field) == tight
    loosened = combine(None, {}, {field: tight}, (field, wide))
    assert getattr(loosened, field) == tight
    assert source(loosened, field)[-1] != "brief"


def test_each_limit_names_the_layer_and_the_line_that_set_it():
    limits = combine(
        {"max_job_usd": 25}, {"budget_usd": 5, "working_minutes": 90}, {}, ("budget_usd", "2.50")
    )
    assert limits.budget_usd == Decimal("2.50")
    [entry] = [entry for entry in limits.sources if entry.field == "budget_usd"]
    assert (entry.layer, entry.clause_id) == ("brief", "cls_budget_usd")
    assert source(limits, "working_minutes") == ["default"]


def test_a_job_may_ask_for_more_than_the_default_but_not_than_the_organisation_allows():
    assert combine({"max_job_usd": 25}, {"budget_usd": 5}, {"budget_usd": 12}).budget_usd == 12
    limits = combine({"max_job_usd": 25}, {"budget_usd": 5}, {"budget_usd": 100})
    assert limits.budget_usd == 25
    assert source(limits, "budget_usd") == ["organisation"]


def test_a_brief_cannot_be_the_first_to_consent_to_unknown_prices():
    assert combine(None, {}, {}, ("allow_unknown_price", True)).allow_unknown_price is False
    assert combine(None, {}, {"allow_unknown_price": True}).allow_unknown_price is True


def test_allowed_sites_keep_what_all_layers_allow_including_subdomains():
    limits = combine(
        {"allowed_domains": ["gov.uk", "example.com"]},
        None,
        {"allowed_domains": ["https://www.data.gov.uk/", "EXAMPLE.com", "elsewhere.org"]},
        ("allowed_domains", ["shop.example.com", "gov.uk"]),
    )
    assert limits.allowed_domains == ["data.gov.uk", "shop.example.com"]
    assert limits.source_mode == SourceMode.OPEN


def test_no_site_in_common_means_no_web_and_not_any_web():
    limits = combine({"allowed_domains": ["gov.uk"]}, None, {"allowed_domains": ["example.com"]})
    assert limits.source_mode == SourceMode.SUPPLIED_ONLY
    assert limits.allowed_domains == ["gov.uk"]
    assert source(limits, "source_mode") == ["job"]


def test_blocked_sites_add_up():
    limits = combine({"blocked_domains": ["a.example"]}, None, {"blocked_domains": ["B.example"]})
    assert limits.blocked_domains == ["a.example", "b.example"]
    assert source(limits, "blocked_domains") == ["organisation", "job"]


def test_no_model_in_common_means_none_and_not_any():
    assert combine({"allowed_models": ["g/a", "g/b"]}, None, {"allowed_models": ["g/b"]}) == (
        combine({"allowed_models": ["g/a", "g/b"]}, None, {"allowed_models": ["g/b", "g/c"]})
    )
    limits = combine({"allowed_models": ["g/a"]}, None, {"allowed_models": ["g/b"]})
    assert limits.allowed_models == [NO_MODEL]


def test_permissions_take_the_strictest_and_cover_every_verb():
    limits = combine(
        {"permissions": {"share": "ask", "change": "allow"}},
        None,
        {"permissions": {"share": "allow", "change": "deny"}},
        ("permissions", {"inspect": "deny"}),
    )
    assert limits.permissions == {
        Verb.INSPECT: Permission.DENY,
        Verb.DRAFT: Permission.ALLOW,
        Verb.CHANGE: Permission.DENY,
        Verb.SHARE: Permission.ASK,
        Verb.PUBLISH: Permission.ASK,  # nobody said anything, so it asks
        Verb.SPEND: Permission.ASK,
    }
    assert source(limits, "permissions.share") == ["organisation"]
    assert source(limits, "permissions.change") == ["job"]
    assert source(limits, "permissions.inspect") == ["brief"]


@pytest.mark.parametrize(("field", "value"), [("budget_usd", "lots"), ("budgets", 3)])
def test_a_line_that_makes_no_sense_is_an_error_and_never_ignored(field, value):
    with pytest.raises(Invalid):
        brief_layer(field, value, "cls_1")


@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("ann@ok.example", Permission.ALLOW),
        ("ann@ok.example, eve@mail.bad.example", Permission.DENY),
        ("https://bad.example/a,ok.example", Permission.DENY),
        ("https://BAD.example./x", Permission.DENY),
        ("https://notbad.example/", Permission.ASK),  # beyond the sites this job uses
        ("https://api.ok.example/", Permission.ALLOW),
    ],
)
def test_where_it_goes_matters(destination, expected):
    limits = EffectiveLimits(
        permissions={Verb.SHARE: Permission.ALLOW},
        blocked_domains=["bad.example"],
        allowed_domains=["ok.example"],
    )
    assert permission(limits, Verb.SHARE, destination) == expected


async def test_a_withdrawn_line_no_longer_limits(services, policy: Policy):
    async with services.database.session() as session:
        job = job_row(
            brief_limits=[{"field": "budget_usd", "value": "1", "clause_id": "cls_1"}],
            limits={"working_minutes": 30},
        )
        clause = ClauseRow(
            id="cls_1", job_id=job.id, number=1, text="Under $1", origin=ClauseOrigin.STATED
        )
        session.add_all([job, clause])
    limits = await policy.effective(job.id)
    assert (limits.budget_usd, limits.working_minutes) == (1, 30)
    async with services.database.session() as session:
        (await session.get_one(ClauseRow, "cls_1")).active = False
    assert (await policy.effective(job.id)).budget_usd == 5
