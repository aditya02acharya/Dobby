"""Limits written in a request, checked and given their types.

Triage reads them, so they can be wrong. One is kept only when the words it was read from are in
the request and its value makes sense. A limit the person never stated would cost them work, and
one that is misread in silence would cost them more: "2 hours" is not 2 minutes. So the amount, its
unit and any date have to agree with those words as well: see `stated_amounts`.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, tzinfo
from typing import Any

from pydantic import TypeAdapter, ValidationError

from dobby.contract import Limits, SourceMode, Verb
from dobby.contract.base import Amount
from dobby.prompts.schemas import StatedLimit
from dobby.sources.addresses import BadAddress, read_target
from dobby.sources.domains import plain_domain

from .stated_amounts import disagreement

_NUMBER = re.compile(
    r"(?:US)?\$?\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:\$|USD|(?:dollar|minute|min|day)s?)?",
    re.IGNORECASE,
)
_FORBIDDABLE = {Verb.CHANGE, Verb.SHARE, Verb.PUBLISH, Verb.SPEND}


@dataclass(frozen=True)
class ReadLimits:
    kept: list[tuple[StatedLimit, str, Any]]  # with the field of `Limits` and its JSON value
    # With the reason. When the words are in the request but the value is not usable, the person did
    # state a limit: tell them, instead of dropping it silently.
    refused: list[tuple[StatedLimit, str]]

    @property
    def values(self) -> dict[str, Any]:
        return {field: value for _, field, value in self.kept}


def read_limits(
    stated: Sequence[StatedLimit], request: str, zone: tzinfo = UTC, *, now: datetime | None = None
) -> ReadLimits:
    """`zone` is where the person is: a date without a time means the end of that day there.

    With `now`, a deadline that has passed is refused. A model that takes the wrong year would
    otherwise end the job before it began.
    """
    kept: dict[str, tuple[StatedLimit, str, Any]] = {}
    refused = []
    said = f" {_plain(request)} "
    for limit in stated:
        if not _plain(limit.words) or f" {_plain(limit.words)} " not in said:
            refused.append((limit, "The request does not contain the words it was read from."))
            continue
        try:
            field, value = _typed(limit, zone)
        except ValueError, ValidationError:
            refused.append((limit, f"{limit.value!r} is not a value for {limit.field}."))
            continue
        if why := disagreement(field, value, limit.words):
            refused.append((limit, why))
            continue
        if field == "deadline_at" and now and datetime.fromisoformat(value) <= now:
            refused.append((limit, f"{limit.value} has passed already."))
            continue
        kept.setdefault(field, (limit, field, value))
    return ReadLimits(list(kept.values()), refused)


def _typed(limit: StatedLimit, zone: tzinfo) -> tuple[str, Any]:
    match limit.field:
        case "budget_usd":
            return "budget_usd", _json(Amount, _number(limit.value))
        case "working_minutes" | "freshness_days":
            minutes_or_days = _json(int, _number(limit.value))
            Limits.model_validate({limit.field: minutes_or_days})
            return limit.field, minutes_or_days
        case "deadline_at" | "as_of":
            return limit.field, _moment(limit.value.strip(), zone).isoformat()
        case "source_mode":
            return "source_mode", _json(SourceMode, limit.value)
        case "allowed_domains" | "blocked_domains":
            return limit.field, _hosts(limit.value)
        case "forbid":
            verbs = {Verb(word.strip()) for word in limit.value.lower().split(",") if word.strip()}
            if not verbs or not verbs <= _FORBIDDABLE:
                raise ValueError(limit.value)
            return "permissions", dict.fromkeys(sorted(verbs), "deny")


def _moment(text: str, zone: tzinfo) -> datetime:
    if len(text) == len("2026-12-31"):
        return datetime.combine(date.fromisoformat(text), time(23, 59, 59), zone)
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=zone)


def _json(kind: Any, value: str) -> Any:
    adapter = TypeAdapter(kind)
    return adapter.dump_python(adapter.validate_python(value), mode="json")


def _number(text: str) -> str:
    found = _NUMBER.fullmatch(text.strip())
    if found is None:
        raise ValueError(text)
    return found[1].replace(",", "")


def _hosts(text: str) -> list[str]:
    """All of them or none: a site that is left out in silence would be read after all."""
    hosts = []
    for written in re.split(r"[,;\s]+", text.strip(" ,;.")):
        try:
            host = read_target(f"http://{plain_domain(written)}").host
        except BadAddress as problem:
            raise ValueError(written) from problem
        if "." not in host:
            raise ValueError(written)
        hosts.append(host)
    return hosts


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w.$€£%]+|\.(?!\w)", " ", text.casefold()).split())
