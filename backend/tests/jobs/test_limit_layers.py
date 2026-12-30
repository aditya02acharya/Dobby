"""Whatever the layers say, taken together they are never wider than any one of them."""

import random
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest

from dobby.actions.limits import NO_MODEL, is_stricter
from dobby.actions.policy import limits_of
from dobby.contract import (
    EffectiveLimits,
    Limits,
    OrganisationPolicy,
    Permission,
    Settings,
    SourceMode,
    Verb,
)
from dobby.sources.domains import belongs_to
from tests.support.rows import MOMENT, job_row

_SITES = ["example.com", "docs.example.com", "other.example", "news.example"]
_MODELS = ["gw/a", "gw/b", "gw/c"]
_SMALLER_IS_STRICTER = ("budget_usd", "working_minutes", "freshness_days", "deadline_at", "as_of")
_TRUE_IS_STRICTER = ("budget_firm", "model_locked", "require_no_training")


def _some[T](chance: random.Random, values: list[T]) -> list[T]:
    return chance.sample(values, chance.randint(0, len(values)))


def _permissions(chance: random.Random) -> dict[Verb, Permission]:
    return {verb: chance.choice(list(Permission)) for verb in _some(chance, list(Verb))}


def _limits(chance: random.Random) -> dict[str, Any]:
    """Any limits a person or a line of a brief could state, each field present or not."""
    offered: dict[str, Any] = {
        "budget_usd": str(chance.randint(1, 40)),
        "budget_firm": chance.random() < 0.5,
        "deadline_at": (MOMENT + timedelta(hours=chance.randint(1, 99))).isoformat(),
        "working_minutes": chance.randint(1, 600),
        "source_mode": chance.choice(list(SourceMode)).value,
        "as_of": (MOMENT - timedelta(days=chance.randint(1, 99))).isoformat(),
        "freshness_days": chance.randint(1, 400),
        "allowed_domains": _some(chance, _SITES),
        "blocked_domains": _some(chance, _SITES),
        "permissions": _permissions(chance),
        "allowed_models": _some(chance, _MODELS),
        "model_locked": chance.random() < 0.5,
        "allow_unknown_price": chance.random() < 0.5,
        "require_no_training": chance.random() < 0.5,
    }
    return {name: offered[name] for name in _some(chance, list(offered))}


def _settings(chance: random.Random) -> Settings:
    organisation = OrganisationPolicy(
        max_job_usd=chance.choice([None, Decimal(chance.randint(1, 40))]),
        max_day_usd=None,
        permissions=_permissions(chance),
        allowed_domains=_some(chance, _SITES),
        blocked_domains=_some(chance, _SITES),
        allowed_models=_some(chance, _MODELS),
        require_no_training=chance.random() < 0.5,
    )
    return Settings(organisation=organisation, defaults=Limits.model_validate(_limits(chance)))


def _wider(narrow: EffectiveLimits, than: Limits) -> list[str]:
    """The fields that `than` states in which `narrow` allows something it rules out."""
    said = than.model_fields_set
    wider = []
    for field in _SMALLER_IS_STRICTER:
        bound, value = getattr(than, field), getattr(narrow, field)
        if bound is not None and (value is None or value > bound):
            wider.append(field)
    wider += [
        field
        for field in _TRUE_IS_STRICTER
        if field in said and getattr(than, field) and not getattr(narrow, field)
    ]
    refuses_unknown = "allow_unknown_price" in said and not than.allow_unknown_price
    if refuses_unknown and narrow.allow_unknown_price:
        wider.append("allow_unknown_price")
    no_web = narrow.source_mode == SourceMode.SUPPLIED_ONLY
    if than.source_mode == SourceMode.SUPPLIED_ONLY and not no_web:
        wider.append("source_mode")
    if not set(than.blocked_domains) <= set(narrow.blocked_domains):
        wider.append("blocked_domains")
    inside = narrow.allowed_domains and all(
        belongs_to(site, than.allowed_domains) for site in narrow.allowed_domains
    )
    if than.allowed_domains and not (inside or no_web):
        wider.append("allowed_domains")
    models = set(narrow.allowed_models) - {NO_MODEL}
    if than.allowed_models and not models <= set(than.allowed_models):
        wider.append("allowed_models")
    if than.allowed_models and not narrow.allowed_models:
        wider.append("allowed_models")  # an empty list would mean any model
    wider += [
        f"permissions.{verb}"
        for verb, bound in than.permissions.items()
        if is_stricter(bound, narrow.permissions[verb])
    ]
    return wider


def _lines(chance: random.Random, clause_id: str) -> list[dict[str, Any]]:
    """Limits as lines of a brief state them. About actions they can only forbid
    (`prompts.stated_limits`), so that is all these do."""
    stated = _limits(chance)
    if "permissions" in stated:
        stated["permissions"] = dict.fromkeys(stated["permissions"], Permission.DENY)
    return [
        {"field": field, "value": value, "clause_id": clause_id} for field, value in stated.items()
    ]


def _job(stated: dict[str, Any], lines: list[dict[str, Any]]) -> Any:
    return job_row(limits=stated, brief_limits=lines)


@pytest.mark.parametrize("seed", range(400))
def test_no_layer_widens_another(seed: int) -> None:
    chance = random.Random(seed)
    settings, stated = _settings(chance), _limits(chance)
    lines = [
        line for number in range(chance.randint(0, 4)) for line in _lines(chance, f"cls_{number}")
    ]

    limits = limits_of(_job(stated, lines), settings, withdrawn=set())

    organisation = settings.organisation
    outer = Limits(
        budget_usd=organisation.max_job_usd,
        permissions=organisation.permissions,
        allowed_domains=organisation.allowed_domains,
        blocked_domains=organisation.blocked_domains,
        allowed_models=organisation.allowed_models,
        require_no_training=organisation.require_no_training,
    )
    assert _wider(limits, outer) == [], "wider than the organisation allows"
    assert _wider(limits, Limits.model_validate(stated)) == [], "wider than the job asked for"
    for line in lines:
        said = Limits.model_validate({line["field"]: line["value"]})
        assert _wider(limits, said) == [], f"wider than the line {line}"


@pytest.mark.parametrize("seed", range(200))
def test_one_more_line_of_the_brief_only_narrows(seed: int) -> None:
    chance = random.Random(seed)
    settings, stated = _settings(chance), _limits(chance)
    lines = _lines(chance, "cls_1")
    before = limits_of(_job(stated, []), settings, withdrawn=set())

    after = limits_of(_job(stated, lines), settings, withdrawn=set())

    assert _wider(after, before) == []
