"""Combining the layers of limits. Pure functions: `policy` supplies the layers.

The organisation is the outer bound. What a job asks for stands in place of the defaults, because
defaults are for work that says nothing. Below that, every layer can only narrow.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from dobby.contract import (
    EffectiveLimits,
    Limits,
    LimitSource,
    OrganisationPolicy,
    Permission,
    SourceMode,
    Verb,
)
from dobby.core.errors import Invalid
from dobby.sources.domains import belongs_to, plain_domain

# In `allowed_models` an empty list means "any", so "none at all" needs a value of its own. No
# model has this reference, and it explains itself wherever it is displayed.
NO_MODEL = "(no model is allowed by every limit)"

_STRICTNESS = {Permission.ALLOW: 0, Permission.ASK: 1, Permission.DENY: 2}
_WITHOUT_ASKING = frozenset({Verb.INSPECT, Verb.DRAFT})

# Amounts and consents that a job decides for itself, inside what the organisation allows. If the
# defaults bounded these too, nobody could give one large job more than the usual budget.
_OVER_DEFAULTS = ("budget_usd", "budget_firm", "working_minutes", "allow_unknown_price")


@dataclass(frozen=True)
class Layer:
    name: str  # "organisation" | "default" | "job" | "brief"
    limits: Limits  # only the fields it sets
    clause_id: str | None = None


def organisation_layer(policy: OrganisationPolicy) -> Layer:
    limits = Limits(
        budget_usd=policy.max_job_usd,
        allowed_domains=policy.allowed_domains,
        blocked_domains=policy.blocked_domains,
        allowed_models=policy.allowed_models,
        permissions=policy.permissions,
        require_no_training=policy.require_no_training,
    )
    return Layer("organisation", limits)


def default_layer(defaults: Limits, job: Limits) -> Layer:
    """The defaults for what the job does not decide itself.

    Every other field is given, set or not, so that no layer below is the first to speak and
    could loosen something by it.
    """
    decided = {name for name in _OVER_DEFAULTS if _is_set(job, name)}
    kept = {name: getattr(defaults, name) for name in Limits.model_fields if name not in decided}
    return Layer("default", Limits(**kept))


def brief_layer(field: str, value: Any, clause_id: str | None) -> Layer:
    """A limit stated in the request. Use this to check one before storing it, too."""
    try:
        return Layer("brief", Limits.model_validate({field: value}), clause_id)
    except ValidationError as error:
        # Ignoring it would quietly drop something the person asked for.
        raise Invalid(
            f'A line of the brief sets the limit "{field}" to {value!r}, which makes no sense. '
            "Correct or withdraw that line."
        ) from error


def narrow(layers: Sequence[Layer]) -> EffectiveLimits:
    """The strictest of all layers, naming the one behind each limit."""
    values: dict[str, Any] = {}
    sources: list[LimitSource] = []
    for field, stricter in _RULES.items():
        value: Any = None
        for layer in layers:
            if not _is_set(layer.limits, field):
                continue
            offered = getattr(layer.limits, field)
            if field.endswith("_domains"):
                offered = _domains(offered)
            narrowed = offered if value is None else stricter(value, offered)
            if narrowed != value:
                sources = _record(sources, field, layer, replace=field not in _GATHERED)
            value = narrowed
        if value is not None:
            values[field] = value
    permissions, permission_sources = _permissions(layers)
    limits = EffectiveLimits(
        **values, permissions=permissions, sources=[*sources, *permission_sources]
    )
    return _without_any_site(layers, limits)


def _is_set(limits: Limits, field: str) -> bool:
    """None and an empty list say nothing. A plain default value of the class does not either."""
    return field in limits.model_fields_set and getattr(limits, field) not in (None, [], {})


def _record(
    sources: list[LimitSource], field: str, layer: Layer, *, replace: bool
) -> list[LimitSource]:
    kept = [source for source in sources if not (replace and source.field == field)]
    return [*kept, LimitSource(field=field, layer=layer.name, clause_id=layer.clause_id)]


def _permissions(layers: Sequence[Layer]) -> tuple[dict[Verb, Permission], list[LimitSource]]:
    """Every verb gets an answer. One that no layer mentions is asked about if it has effects."""
    permissions: dict[Verb, Permission] = {}
    sources: list[LimitSource] = []
    for verb in Verb:
        for layer in layers:
            offered = layer.limits.permissions.get(verb)
            current = permissions.get(verb)
            if offered is not None and (current is None or is_stricter(offered, current)):
                permissions[verb] = offered
                sources = _record(sources, f"permissions.{verb}", layer, replace=True)
        unsaid = Permission.ALLOW if verb in _WITHOUT_ASKING else Permission.ASK
        permissions.setdefault(verb, unsaid)
    return permissions, sources


def is_stricter(one: Permission, other: Permission) -> bool:
    return _STRICTNESS[one] > _STRICTNESS[other]


def _without_any_site(layers: Sequence[Layer], limits: EffectiveLimits) -> EffectiveLimits:
    """Allow lists without a site in common permit none, which is what removing the web does.

    `allowed_domains` cannot say so itself, because empty means "any".
    """
    listed = [layer for layer in layers if layer.limits.allowed_domains]
    if not listed or limits.allowed_domains:
        return limits
    last = listed[-1]
    source = LimitSource(field="source_mode", layer=last.name, clause_id=last.clause_id)
    others = [entry for entry in limits.sources if entry.field != "source_mode"]
    return limits.model_copy(
        update={
            "allowed_domains": _domains(listed[0].limits.allowed_domains),  # what it narrowed
            "source_mode": SourceMode.SUPPLIED_ONLY,
            "sources": [*others, source],
        }
    )


def _domains(listed: Sequence[str]) -> list[str]:
    return sorted({plain_domain(name) for name in listed})


def _common_domains(one: Sequence[str], other: Sequence[str]) -> list[str]:
    """`example.com` with `docs.example.com` leaves the narrower `docs.example.com`."""
    inner = {a for a in one if belongs_to(a, other)} | {b for b in other if belongs_to(b, one)}
    return sorted(inner)


def _common_models(one: Sequence[str], other: Sequence[str]) -> list[str]:
    return [ref for ref in one if ref in other] or [NO_MODEL]


def _stricter_mode(one: SourceMode, other: SourceMode) -> SourceMode:
    return SourceMode.SUPPLIED_ONLY if SourceMode.SUPPLIED_ONLY in (one, other) else one


def _either(one: bool, other: bool) -> bool:
    return one or other


def _both(one: bool, other: bool) -> bool:
    return one and other


_RULES: dict[str, Callable[[Any, Any], Any]] = {
    "budget_usd": min,
    "budget_firm": _either,
    "deadline_at": min,
    "working_minutes": min,
    "source_mode": _stricter_mode,
    "as_of": min,
    "freshness_days": min,
    "allowed_domains": _common_domains,
    "blocked_domains": lambda one, other: sorted({*one, *other}),
    "allowed_models": _common_models,
    "model_locked": _either,
    "allow_unknown_price": _both,
    "require_no_training": _either,
}
# Lists where several layers can each contribute, so each of them is named.
_GATHERED = frozenset({"allowed_domains", "blocked_domains", "allowed_models"})
