"""Checks of the job as a whole: its files together, its sources and its limits."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta

from dobby.checks.context import CheckContext
from dobby.checks.nature import WORKBOOKS
from dobby.checks.opening import suffix
from dobby.checks.records import JobRecords, Subject
from dobby.checks.registry import Checker, CheckResult, Scope, Watch, failed, passed
from dobby.checks.words import count, ended, listed, quoted
from dobby.contract import MaterialUse, SourceKind, SourceMode
from dobby.core.domains import refusal
from dobby.organisation.access import Authority
from dobby.sources.languages import language_of
from dobby.sources.material_rows import Item
from dobby.store.tables import FactRow, SourceRow

from .beside import other_value
from .every_file import text_proof
from .stating import states

_FROM_OUTSIDE = {SourceKind.WEB: "the web", SourceKind.TOOL: "a connected system"}


class FactsAgree(Checker):
    key = "facts_agree"
    name = "Shared figures agree everywhere"
    description = "A figure used in several files is the same in all of them."
    closes_when = "every file says the same as the others, with the current figures"
    scope = Scope.JOB
    watches = frozenset({Watch.EVERY_FILE, Watch.FACTS})

    def applies(self, subject: Subject) -> bool:
        records = subject.records
        return bool(records.facts) or any(each.stale_reason for each in records.deliverables)

    async def run(self, ctx: CheckContext) -> CheckResult:
        records = ctx.records
        late = [each for each in records.deliverables if each.stale_reason]
        problems = [f"{each.filename} was not updated: {each.stale_reason}" for each in late]
        plain = [f"“{each.title}” is behind the other files." for each in late]
        places, wrong = 0, dict[str, None]()
        for deliverable in records.deliverables:
            facts = [fact for fact in records.facts if deliverable.id in fact.deliverable_ids]
            if not facts or not records.version(deliverable):
                continue
            text = await ctx.text(deliverable)
            workbook = suffix(deliverable.filename) in WORKBOOKS
            places += len(facts)
            for fact in facts:
                if why := _difference(text, fact, workbook=workbook):
                    wrong[f"fact:{fact.key}"] = None
                    problems.append(f"{deliverable.title} {why}")
                    plain.append(
                        f"“{deliverable.title}” does not have the figure for {quoted(fact.key)} "
                        "that was agreed for all files."
                    )
        if problems:
            result = failed(problems[0], text_proof("Differences", problems), plain=plain[0])
            return replace(result, about=tuple(wrong))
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
    is_theirs = True
    watches = frozenset({Watch.SOURCES, Watch.LIMITS, Watch.CLAIMS})
    waive_needs = Authority.APPROVE
    disclosed = True  # that a page gives no date

    def applies(self, subject: Subject) -> bool:
        return bool(subject.records.sources)

    async def run(self, ctx: CheckContext) -> CheckResult:
        records = ctx.records
        cited = {each.source_id for rows in records.evidence.values() for each in rows}
        against = [
            (source, why) for source in records.sources if (why := _against_limits(records, source))
        ]
        used = [(source, why) for source, why in against if source.id in cited]
        if used:
            problems = [
                f"Source {source.number}, {quoted(source.title, most=80)}: {why}"
                for source, why in used
            ]
            return failed(
                problems[0],
                text_proof("Sources", problems),
                plain=f"It rests on {quoted(used[0][0].title, most=80)}, which your limits do not "
                "allow.",
            )
        unused = _ruled_out_later([source for source, _ in against])
        undated = [
            source
            for source in records.sources
            if source.id in cited and source.kind == SourceKind.WEB and source.published_at is None
        ]
        if undated and (records.limits.as_of or records.limits.freshness_days):
            return passed(
                f"{count(len(undated), 'cited page')} states no date, so nobody can tell whether "
                f"your limit on dates was kept there.{unused}",
                text_proof("Without a date", [f"{s.number}. {s.title}" for s in undated]),
            )
        looked_at = count(len(records.sources), "source")
        return passed(unused.strip() or f"{looked_at} looked at, all within your limits.")


def _ruled_out_later(sources: Sequence[SourceRow]) -> str:
    """Nobody can unread a page, and what no statement rests on does no harm."""
    if not sources:
        return ""
    noun = "page" if all(each.kind == SourceKind.WEB for each in sources) else "source"
    were = "was" if len(sources) == 1 else "were"
    them = "it" if len(sources) == 1 else "them"
    return (
        f" {count(len(sources), noun)} {were} opened before you ruled {them} out. "
        f"Nothing rests on {them}."
    )


def _against_limits(records: JobRecords, source: SourceRow) -> str:
    limits, published = records.limits, source.published_at
    if limits.source_mode == SourceMode.SUPPLIED_ONLY and source.kind in _FROM_OUTSIDE:
        return f"it is from {_FROM_OUTSIDE[source.kind]}, and only supplied documents were allowed."
    if source.kind == SourceKind.WEB and source.url and (why := refusal(source.url, limits)):
        return why
    if published is None:
        return ""
    if limits.as_of and published > limits.as_of:
        return f"it was published on {_day(published)}, after {_day(limits.as_of)}."
    if limits.freshness_days and source.kind == SourceKind.WEB:
        oldest = records.opened_at - timedelta(days=limits.freshness_days)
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
    until = 1  # `material_covered` says more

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


class MaterialCovered(Checker):
    """Counted from the records of what a model was sent. The agent never says itself how much it
    read, and nobody has to read all of a file that was only looked up."""

    key = "material_covered"
    name = "How much of your material was read"
    description = (
        "Files that the result has to deal with completely were read completely, and every file "
        "given for its facts was opened."
    )
    closes_when = "the rest has been read, or somebody accepts that it was not"
    scope = Scope.JOB
    watches = frozenset({Watch.SUPPLIED, Watch.USES, Watch.PARTS, Watch.OPENED, Watch.PROMISES})
    since = 2

    def applies(self, subject: Subject) -> bool:
        return bool(_to_be_read(subject.records))

    async def run(self, ctx: CheckContext) -> CheckResult:
        records, material = ctx.records, _to_be_read(ctx.records)
        promised = {file_id for each in records.deliverables for file_id in each.covers_file_ids}
        covered = [item for item in records.material if item.file.id in promised]
        half_read = [item for item in covered if not records.read[item.letter].is_complete]
        unopened = [
            item
            for item in records.material
            if item.use == MaterialUse.FACTS and item.file.id not in records.opened
        ]
        rest = tuple(
            ended(_unread(records, item))
            for item in material
            # Of those two the result of the check itself says it.
            if item not in [*unopened, *half_read]
            and not records.read[item.letter].is_complete
            and not _was_repaired(records, item)
        )
        rest += tuple(  # what Dobby could not read itself is complete once a model looked at it
            f"{item.name} was read by sight, which no program can check. "
            "Compare what matters to you with it."
            for item in material
            if _is_seen_only(item) and records.read[item.letter].is_complete
        )
        proof = text_proof("What was read", [_how_much(records, item) for item in material])
        if half_read or unopened:
            damaged = [item for item in unopened if not item.file.readable]
            parts = {item.letter: _part_of(records, item) for item in [*unopened, *half_read]}
            result = failed(
                _what_is_missing(records, half_read, unopened),
                proof,
                plain=f"Dobby cannot read {listed(item.name for item in damaged)}."
                if damaged
                else f"Not read: {listed(parts.values())}.",
                to_do="Add a copy that opens, or accept it without." if damaged else "",
            )
        else:
            opened = sum(item.file.id in records.opened for item in material)
            result = passed(f"{opened} of {count(len(material), 'file')} opened.", proof)
        shows = " ".join(
            f"{_share(records, item)} of {item.letter} {_was(records, item)} read."
            for item in covered
            if item not in half_read and records.read[item.letter].coverage.words
        )
        return replace(result, shows=shows, not_tried=rest)


def _to_be_read(records: JobRecords) -> list[Item]:
    """Without what is there for its look: nobody reads that, so it is not missing either."""
    return [item for item in records.material if item.use != MaterialUse.LOOK]


def _is_seen_only(item: Item) -> bool:
    lacks = [each.act for each in item.receipt.missing]
    return not item.file.readable if not lacks else any(act != "calculate" for act in lacks)


def _what_is_missing(
    records: JobRecords, half_read: Sequence[Item], unopened: Sequence[Item]
) -> str:
    begun = [item for item in half_read if item not in unopened]
    said = []
    if begun:
        rest = listed(_lowered(records.read[item.letter].unread) for item in begun)
        said.append(
            f"The result has to deal with all of {_named(begun)}, and this was not read: {rest}."
        )
    if damaged := [item for item in unopened if not item.file.readable]:
        said.append(f"Dobby cannot read {_named(damaged)}.")
    if missed := [item for item in unopened if item.file.readable]:
        said.append(f"Not opened: {_named(missed)}.")
    return " ".join(said)


def _named(items: Sequence[Item]) -> str:
    return listed(f"{item.letter}, {item.name}" for item in items)


def _how_much(records: JobRecords, item: Item) -> str:
    read = records.read[item.letter].coverage
    words = read.words or ("Opened" if item.file.id in records.opened else "Not opened")
    program = ". A program opened it" if read.by_program else ""
    note = f". {item.file.note}" if item.file.note else ""
    return f"{item.letter}, {item.name}: {words}{program}{note}"


def _unread(records: JobRecords, item: Item) -> str:
    """For the person, who knows a file by its name and not by its letter."""
    reading = records.read[item.letter]
    if item.file.note and reading.unread.startswith("What could not be read"):
        return f"{item.name}: {item.file.note}"
    unread = _part_of(records, item)
    if reading.coverage.by_program:
        return f"Only a program went through {unread}, so something there may have been missed"
    return f"Not read: {unread}"


def _part_of(records: JobRecords, item: Item) -> str:
    """What of it was not read, as in "pages 40 to 312 of report.pdf"."""
    return f"{_lowered(records.read[item.letter].unread).removesuffix(item.letter)}{item.name}"


def _was_repaired(records: JobRecords, item: Item) -> bool:
    """A fault in code is looked for with programs, and trying the repair shows more than reading.
    Nobody has tried the rest of a contract or a workbook."""
    is_code = item.is_archive or language_of(item.name) != ""
    by_program = records.read[item.letter].coverage.by_program
    return item.use == MaterialUse.CHANGE and is_code and by_program


def _share(records: JobRecords, item: Item) -> str:
    """ "All 6 pages of A were read", and of a text without units "All of A was read"."""
    words = records.read[item.letter].coverage.words
    return "All" if words == "All of it" else words


def _was(records: JobRecords, item: Item) -> str:
    return "were" if records.read[item.letter].coverage.of > 1 else "was"


def _lowered(words: str) -> str:
    """ "Pages 1 to 3 of C" within a sentence. A letter stays as it is."""
    return words if len(words.split()) == 1 else words[0].lower() + words[1:]
