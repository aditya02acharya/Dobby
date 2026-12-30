"""Limits as a person states them: checked against the organisation, and kept as they were said.

How the layers combine once a job runs is decided in `actions.limits`.
"""

from datetime import datetime
from typing import Any

from dobby.actions.limits import Layer, is_stricter, narrow, organisation_layer
from dobby.contract import Limits, OrganisationPolicy, Permission, Verb
from dobby.core.errors import Invalid

_MONEY = "The organisation allows at most ${most:f} for one job. Ask for that or less."


def as_stated(limits: Limits | None) -> dict[str, Any]:
    """Only what the person set. Anything else keeps following the defaults, even as they change."""
    if limits is None:
        return {}
    stated = limits.model_dump(mode="json", exclude_unset=True)
    return {name: value for name, value in stated.items() if value not in (None, [], {})}


def with_change(stated: dict[str, Any], change: Limits) -> dict[str, Any]:
    """`stated` with the fields that `change` sets. Setting one to nothing restores its default."""
    kept = {name: value for name, value in stated.items() if name not in change.model_fields_set}
    result = kept | as_stated(change)
    if change.permissions:  # each is a limit of its own, so the others stay
        result["permissions"] = stated.get("permissions", {}) | result["permissions"]
    return result


def require_allowed(limits: Limits, organisation: OrganisationPolicy, at: datetime) -> None:
    """Refuse limits that are wider than the organisation's, naming every one of them.

    They would be narrowed anyway. Saying so now is better than a job that quietly differs from
    what the person asked for.
    """
    problems = [
        {"field": field, "problem": problem}
        for field, problem in [
            *_too_wide(limits, organisation),
            *_already_over(limits, at),
        ]
    ]
    if problems:
        message = " ".join(problem["problem"] for problem in problems)
        raise Invalid(message, problems=problems)


def _too_wide(limits: Limits, organisation: OrganisationPolicy) -> list[tuple[str, str]]:
    problems = []
    most = organisation.max_job_usd
    if limits.budget_usd is not None and most is not None and limits.budget_usd > most:
        problems.append(("budget_usd", _MONEY.format(most=most)))
    if organisation.require_no_training and _states(limits, "require_no_training", value=False):
        text = "The organisation only permits providers that do not train on the data."
        problems.append(("require_no_training", text))
    problems += _permissions(limits.permissions, organisation.permissions)

    both = narrow([organisation_layer(organisation), Layer("job", limits)])
    alone = narrow([Layer("job", limits)])
    for field, thing in (("allowed_domains", "sites"), ("allowed_models", "models")):
        permitted = getattr(organisation, field)
        extra = [name for name in getattr(alone, field) if name not in getattr(both, field)]
        if permitted and getattr(limits, field) and extra:
            text = f"The organisation does not permit these {thing}: {', '.join(extra)}."
            problems.append((field, text))
    return problems


def _permissions(
    asked: dict[Verb, Permission], permitted: dict[Verb, Permission]
) -> list[tuple[str, str]]:
    meaning = {
        Permission.ASK: "wants to be asked each time before Dobby may",
        Permission.DENY: "does not let Dobby",
    }
    return [
        (f"permissions.{verb}", f"The organisation {meaning[permitted[verb]]} {verb}.")
        for verb, permission in asked.items()
        if verb in permitted and is_stricter(permitted[verb], permission)
    ]


def _already_over(limits: Limits, at: datetime) -> list[tuple[str, str]]:
    if limits.deadline_at is not None and limits.deadline_at <= at:
        return [("deadline_at", "The deadline has already passed. Choose a later one.")]
    return []


def _states(limits: Limits, field: str, *, value: object) -> bool:
    return field in limits.model_fields_set and getattr(limits, field) == value
