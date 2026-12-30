"""Why a limit applies: which layer set it, and in whose words."""

from collections.abc import Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from dobby.checks.words import listed, quoted
from dobby.contract import EffectiveLimits, Permission, SourceMode, Verb, Why, WhyRest
from dobby.store.tables import JobBudgetRow

from .sheet import Sheet

_LAYERS = {"organisation": "Your organisation", "default": "The settings for every job"}
_PERMITTED = {
    Permission.ALLOW: "without asking",
    Permission.ASK: "only after a yes",
    Permission.DENY: "not at all",
}


async def limit(sheet: Sheet, field: str) -> Why | None:
    """`field` as `LimitSource` has it: "budget_usd" or "permissions.share"."""
    limits, records = sheet.records.limits, sheet.records
    name, _, verb = field.partition(".")
    say = _WORDS.get(name)
    text = _permission(limits, verb) if verb else say(limits, sheet.zone) if say else ""
    if not text:
        return None
    source = next((each for each in limits.sources if each.field == field), None)
    layer = source.layer if source else ""
    by, at, seq = _LAYERS.get(layer, "Dobby"), None, None
    rest = WhyRest(text="What holds when nobody sets it.")
    if layer in _LAYERS:
        rest = WhyRest(text="It is set under Setup, Limits.")
    elif source:
        by, at = records.job.requested_by, records.job.created_at
        rest = WhyRest(text="It was set with the request.")
        line = next((each for each in records.clauses if each.id == source.clause_id), None)
        if line:
            rest = WhyRest(text=quoted(line.words or line.text), ref=f"l{line.number}")
        elif changed := await sheet.limit_changed(name):
            by, at, seq = changed.actor, changed.at, changed.seq
            rest = WhyRest(text="It was changed after the job was started.")
    checked = "A program sees to it."
    if name == "budget_usd":
        budget = await sheet.session.get(JobBudgetRow, sheet.job_id)
        spent = budget.spent_usd - budget.round_from_usd if budget else 0
        checked = f"A program sees to it. ${spent:.2f} of it is spent."
    return Why(title=text, by=by, at=at, event_seq=seq, rests_on=[rest], checked=checked)


def _day(at: datetime, zone: ZoneInfo) -> str:
    there = at.astimezone(zone)
    return f"{there.day} {there:%B %Y}"


def _permission(limits: EffectiveLimits, verb: str) -> str:
    if verb not in set(Verb):
        return ""
    permitted = limits.permissions.get(Verb(verb), Permission.ASK)
    return f"{verb.capitalize()}: {_PERMITTED[permitted]}."


def _money(limits: EffectiveLimits, _: ZoneInfo) -> str:
    most = limits.budget_usd
    return "" if most is None else f"It may cost at most ${most:.2f}."


def _firm(limits: EffectiveLimits, _: ZoneInfo) -> str:
    return "The amount is a limit." if limits.budget_firm else "The amount is only a guide."


def _unknown_price(limits: EffectiveLimits, _: ZoneInfo) -> str:
    if limits.allow_unknown_price:
        return "Models without a known price may be used."
    return "No model without a known price may be used."


def _deadline(limits: EffectiveLimits, zone: ZoneInfo) -> str:
    at = limits.deadline_at
    return f"It has to end by {at.astimezone(zone):%H:%M} on {_day(at, zone)}." if at else ""


def _sources(limits: EffectiveLimits, _: ZoneInfo) -> str:
    if limits.source_mode == SourceMode.SUPPLIED_ONLY:
        return "Only what was handed over may be used."
    return "The web and what was handed over may be used."


def _said(name: str, words: str) -> Callable[[EffectiveLimits, ZoneInfo], str]:
    """The words with the value in them, or nothing where there is no such limit."""

    def say(limits: EffectiveLimits, zone: ZoneInfo) -> str:
        value: Any = getattr(limits, name)
        if not value:
            return ""
        if isinstance(value, datetime):
            value = _day(value, zone)
        return words.format(listed(value) if isinstance(value, list) else value)

    return say


_WORDS: dict[str, Callable[[EffectiveLimits, ZoneInfo], str]] = {
    "budget_usd": _money,
    "budget_firm": _firm,
    "working_minutes": _said("working_minutes", "It may work for {} minutes."),
    "deadline_at": _deadline,
    "source_mode": _sources,
    "as_of": _said("as_of", "Nothing published after {} counts."),
    "freshness_days": _said("freshness_days", "A source may be {} days old at most."),
    "allowed_domains": _said("allowed_domains", "Only these sites may be used: {}."),
    "blocked_domains": _said("blocked_domains", "These sites may not be used: {}."),
    "allowed_models": _said("allowed_models", "Only these models may be used: {}."),
    "require_no_training": _said("require_no_training", "No provider may train on the data."),
    "allow_unknown_price": _unknown_price,
}
