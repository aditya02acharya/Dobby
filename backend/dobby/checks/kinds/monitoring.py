"""Recurring work: that it starts, tells the right people, is not a nuisance, and ends."""

import re

from dobby.checks.context import CheckContext
from dobby.checks.records import JobRecords
from dobby.checks.registry import Checker, CheckResult, Watch, failed, passed
from dobby.checks.words import listed
from dobby.contract import DeliverableKind, NotifyWhen, Trigger, TriggerKind

from .every_file import text_proof

_IN_WORDS = {
    "trigger": r"\b(?:every|each|daily|weekly|monthly|hourly|when(?:ever)?|cron|schedule[ds]?"
    r"|trigger(?:s|ed)?)\b",
    "recipients": r"\b(?:recipients?|notif(?:y|ies|ied)|sends? (?:to|it)|e-?mail(?:s|ed)?|tells?"
    r"|alerts?)\b",
    "repeats": r"\b(?:only (?:once|when|if)|once (?:per|for each)|duplicat\w+|repeat(?:ed|s)?"
    r"|already (?:sent|told|reported)|unchanged|no change)\b",
    "end": r"\b(?:until|ends?|stops?|expires?|after \d+|last run|no longer)\b",
}


class MonitoringIsSet(Checker):
    key = "monitoring_is_set"
    name = "It is clear when it acts and when it ends"
    description = "What sets it off, who is told, how repeats are avoided and when it ends are set."
    closes_when = "the trigger, the recipients, the rule against repeats and the end are all set"
    kinds = frozenset({DeliverableKind.MONITORING})
    watches = frozenset({Watch.FILE, Watch.STANDING})

    async def run(self, ctx: CheckContext) -> CheckResult:
        text, standing = await ctx.text(), ctx.records.standing
        set_up = _set_up(ctx.records)
        sentences = re.split(r"[.\n]", text)
        lines, absent = [], []
        for aspect, label in (
            ("trigger", "what sets it off"),
            ("recipients", "who is told"),
            ("repeats", "how repeated notices are avoided"),
            ("end", "when it ends"),
        ):
            if found := set_up.get(aspect) or _sentence_with(_IN_WORDS[aspect], sentences):
                lines.append(f"{label}: {found}")
            else:
                absent.append(label)
        if absent:
            return failed(
                f"It is not set {listed(absent)}.", *([text_proof("Set", lines)] if lines else [])
            )
        where = "on the schedule" if standing else "in the text"
        return passed(
            f"Trigger, recipients, repeats and end are set {where}.", text_proof("Set", lines)
        )


def _sentence_with(pattern: str, sentences: list[str]) -> str:
    return next((s.strip() for s in sentences if re.search(pattern, s, re.IGNORECASE)), "")


def _set_up(records: JobRecords) -> dict[str, str]:
    """What the scheduler really has, which counts more than what the text says.

    A person chose all of it. So a notice after every run, or no end, is an answer and no gap.
    """
    row = records.standing
    if row is None:
        return {}
    ends = (
        f"on {row.ends_at:%-d %B %Y}"
        if row.ends_at
        else f"after {row.max_runs} runs"
        if row.max_runs
        else "when somebody stops it, because no end was chosen"
    )
    rules = {
        NotifyWhen.ON_CHANGE: "a notice only when something changed",
        NotifyWhen.ON_PROBLEM: "a notice only when there is a problem",
        NotifyWhen.ALWAYS: "one notice for each run, as chosen",
    }
    return {
        "trigger": _in_words(Trigger.model_validate(row.trigger)),
        "recipients": listed(records.told),
        "repeats": rules[row.notify],
        "end": ends,
    }


def _in_words(trigger: Trigger) -> str:
    match trigger.kind:
        case TriggerKind.CRON:
            return f"the schedule “{trigger.cron}” in the time zone {trigger.timezone}"
        case TriggerKind.ONCE:
            return f"one chosen time, {trigger.at:%-d %B %Y at %H:%M %Z}"
        case TriggerKind.PAGE_CHANGE:
            return f"a change of {trigger.url}, looked at every {trigger.every_minutes} minutes"
        case TriggerKind.WEBHOOK:
            return "a message from another system"
