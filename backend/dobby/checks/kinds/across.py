"""Checks of the job as a whole: its files together, its sources and its limits."""

from datetime import datetime, timedelta

from dobby.checks.context import CheckContext
from dobby.checks.nature import WORKBOOKS
from dobby.checks.opening import suffix
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Watch, failed, passed
from dobby.checks.words import count, listed, quoted
from dobby.contract import SourceKind, SourceMode
from dobby.organisation.access import Authority
from dobby.sources.domains import refusal
from dobby.store.tables import FactRow, SourceRow

from .beside import other_value
from .every_file import text_proof
from .stating import states

_FROM_OUTSIDE = {SourceKind.WEB: "the web", SourceKind.TOOL: "a connected system"}


class FactsAgree(Checker):
    key = "facts_agree"
    name = "Shared figures agree everywhere"
    description = "A figure used in several files is the same in all of them."
    closes_when = "every file has the current value of each shared figure"
    scope = Scope.JOB
    watches = frozenset({Watch.EVERY_FILE, Watch.FACTS})

    def applies(self, subject: Subject) -> bool:
        records = subject.records
        return bool(records.facts) or any(each.stale_reason for each in records.deliverables)

    async def run(self, ctx: CheckContext) -> CheckResult:
        records = ctx.records
        problems = [
            f"{each.title} was not updated: {each.stale_reason}"
            for each in records.deliverables
            if each.stale_reason
        ]
        places = 0
        for deliverable in records.deliverables:
            facts = [fact for fact in records.facts if deliverable.id in fact.deliverable_ids]
            if not facts or not records.version(deliverable):
                continue
            text = await ctx.text(deliverable)
            workbook = suffix(deliverable.filename) in WORKBOOKS
            places += len(facts)
            problems += [
                f"{deliverable.title} {why}"
                for fact in facts
                if (why := _difference(text, fact, workbook=workbook))
            ]
        if problems:
            return failed(problems[0], text_proof("Differences", problems))
        return passed(f"{count(len(records.facts), 'shared figure')} compared in {places} places.")


def _difference(text: str, fact: FactRow, *, workbook: bool) -> str:
    if not states(text, fact.value, fact.unit, workbook=workbook):
        return f"does not have {quoted(fact.key)} as {_shown(fact)}."
    if other := other_value(text, fact.key, fact.value, fact.unit, workbook=workbook):
        return f"gives {quoted(fact.key)} as {other}, not as {_shown(fact)}."
    return ""


def _shown(fact: FactRow) -> str:
    return f"{fact.value} {fact.unit}".strip()


class SourcesAllowed(Checker):
    key = "sources_allowed"
    name = "Only permitted sources were used"
    description = "Every source keeps to the limits on where information comes from and its dates."
    closes_when = "the work rests only on sources that your limits allow"
    scope = Scope.JOB
    watches = frozenset({Watch.SOURCES, Watch.LIMITS, Watch.CLAIMS})
    waive_needs = Authority.APPROVE
    disclosed = True  # that a page gives no date

    def applies(self, subject: Subject) -> bool:
        return bool(subject.records.sources)

    async def run(self, ctx: CheckContext) -> CheckResult:
        records = ctx.records
        cited = {each.source_id for rows in records.evidence.values() for each in rows}
        problems = [
            f"Source {source.number}, {quoted(source.title, most=80)}: {why}"
            for source in records.sources
            if (why := _against_limits(records, source, cited=source.id in cited))
        ]
        if problems:
            return failed(problems[0], text_proof("Sources", problems))
        undated = [
            source
            for source in records.sources
            if source.id in cited and source.kind == SourceKind.WEB and source.published_at is None
        ]
        if undated and (records.limits.as_of or records.limits.freshness_days):
            return passed(
                f"{count(len(undated), 'cited page')} states no date, so nobody can tell whether "
                "your limit on dates was kept there.",
                text_proof("Without a date", [f"{s.number}. {s.title}" for s in undated]),
            )
        return passed(f"{count(len(records.sources), 'source')} looked at, all within your limits.")


def _against_limits(records: JobRecords, source: SourceRow, *, cited: bool) -> str:
    limits, published = records.limits, source.published_at
    if limits.source_mode == SourceMode.SUPPLIED_ONLY and source.kind in _FROM_OUTSIDE:
        return f"it is from {_FROM_OUTSIDE[source.kind]}, and only supplied documents were allowed."
    if source.kind == SourceKind.WEB and source.url and (why := refusal(source.url, limits)):
        return why
    if published is None:
        return ""
    if limits.as_of and published > limits.as_of:
        return f"it was published on {_day(published)}, after {_day(limits.as_of)}."
    if limits.freshness_days and cited and source.kind == SourceKind.WEB:
        oldest = records.job.created_at - timedelta(days=limits.freshness_days)
        if published < oldest:
            return f"it is from {_day(published)}, older than {limits.freshness_days} days."
    return ""


def _day(moment: datetime) -> str:
    return f"{moment:%-d %B %Y}"


class SuppliedFilesRead(Checker):
    """Counted from the records. The agent never says itself how much it covered."""

    key = "supplied_files_read"
    name = "Every file you supplied was opened"
    description = "The record of what was opened includes each file that came with the request."
    closes_when = "each supplied file has been opened"
    scope = Scope.JOB
    watches = frozenset({Watch.SUPPLIED, Watch.OPENED})

    def applies(self, subject: Subject) -> bool:
        return bool(subject.records.files)

    async def run(self, ctx: CheckContext) -> CheckResult:
        files = ctx.records.files
        unread = [each for each in files if each.id not in ctx.records.opened]
        if not unread:
            return passed(f"{count(len(files), 'supplied file')} opened, which is all of them.")
        lines = [f"{each.name}{f': {each.note}' if each.note else ''}" for each in unread]
        return failed(
            f"{len(files) - len(unread)} of {count(len(files), 'file')} opened. "
            f"Not opened: {listed(each.name for each in unread)}.",
            text_proof("Not opened", lines),
        )
