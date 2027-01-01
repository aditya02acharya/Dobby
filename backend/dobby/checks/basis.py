"""What a result was based on, as one hash.

A stored result counts only while the hash of the same things, computed again, is the same. That is
how an edit after the checks passed is noticed, whoever made it and however it was made.
"""

from collections.abc import Iterable
from dataclasses import astuple
from typing import Any

from dobby.choices.view import as_contract, matter_of
from dobby.contract import ActionStatus, MaterialUse
from dobby.core.canonical import fingerprint
from dobby.sources.said import answered
from dobby.store.tables import ActionRow, ClaimRow, DeliverableRow

from .records import JobRecords, Subject
from .registry import Checker, Watch


def basis(
    checker: Checker, subject: Subject, *, leaving_out: frozenset[Watch] = frozenset()
) -> str:
    watched = sorted(checker.watches - leaving_out)
    return fingerprint({watch.value: _READ[watch](subject) for watch in watched})


def _files(records: JobRecords, deliverables: Iterable[DeliverableRow]) -> list[Any]:
    found = []
    for each in deliverables:
        version = records.version(each)
        found.append([each.id, each.kind, each.filename, version.sha256 if version else None])
        if each.look_file_id:  # a file is made anew from it when it is asked for
            found.append(records.looks.get(each.look_file_id))
    return found


def _claims(subject: Subject) -> list[ClaimRow]:
    records = subject.records
    if subject.deliverable is None:
        return [each for each in records.claims if not records.is_left_behind(each.created_at)]
    return subject.records.claims_in(subject.deliverable)


def _claim_basis(subject: Subject) -> list[Any]:
    evidence = subject.records.evidence
    return [
        [claim.number, claim.text, claim.kind, claim.working, claim.input_ids]
        + ([claim.guesses] if claim.guesses else [])
        + [[e.source_id, e.quote, e.located, e.warnings] for e in evidence.get(claim.id, ())]
        for claim in _claims(subject)
    ]


def _support(subject: Subject) -> list[Any]:
    rows = subject.records.evidence_of(_claims(subject))
    return [[row.id, row.support, row.reviewer] for row in rows]


def _clause(subject: Subject) -> list[Any] | None:
    clause = subject.clause
    if clause is None:
        return None
    later = [each["words"] for each in clause.changed_by]
    # Whatever its origin is now: a yes to the line is no reason to judge it again.
    read_from = [clause.words] if clause.command_id else []
    return [clause.text, clause.how_checked, *later, *read_from]


def _purpose(subject: Subject) -> list[str] | None:
    brief = subject.records.brief
    said = [brief.purpose, brief.audience, brief.success] if brief else []
    return said if any(said) else None  # an empty one says as much as none


def _brief(subject: Subject) -> list[Any]:
    records = subject.records
    return [
        records.job.request,
        _purpose(subject),
        [[clause.id, clause.text, clause.required] for clause in records.active_clauses],
        [
            [question.id, question.answer]
            for question in answered(records.questions)
            if not question.agreed  # a yes to what the reviewer was told already
        ],
        [[said.id, said.text] for said in records.instructions if said.text],
    ]


def _conflicts(subject: Subject) -> list[Any]:
    return [
        [row.id, row.summary, row.effect, row.positions, row.resolution]
        for row in subject.records.conflicts
        if not subject.records.is_left_behind(row.created_at)
    ]


def _facts(subject: Subject) -> list[Any]:
    records = subject.records
    stale = [[each.id, each.stale_reason] for each in records.deliverables if each.stale_reason]
    return [
        [[fact.key, fact.value, fact.unit, fact.deliverable_ids] for fact in records.facts],
        stale,
    ]


def _sources(subject: Subject) -> list[Any]:
    return [
        [row.id, row.kind, row.url, row.published_at, row.private, row.text_sha256]
        for row in subject.records.sources
        if not subject.records.is_left_behind(row.retrieved_at)
    ]


def _limits(subject: Subject) -> dict[str, Any]:
    fields = {"source_mode", "as_of", "freshness_days", "allowed_domains", "blocked_domains"}
    limits = subject.records.limits
    # "At most 30 days old" is counted anew in each round.
    since = {"since": subject.records.opened_at} if limits.freshness_days else {}
    return limits.model_dump(mode="json", include=fields) | since


def _actions(subject: Subject) -> list[Any]:
    return [
        [row.id, row.fingerprint, *_became(subject.records, row), row.decided_by]
        for row in subject.records.actions
    ]


def _became(records: JobRecords, row: ActionRow) -> list[Any]:
    """The end of a job closes what is still open, which says nothing new about the result."""
    if row.status == ActionStatus.VOIDED and records.cut_short(row):
        return [ActionStatus.APPROVED if row.decided_by else ActionStatus.PROPOSED, ""]
    return [row.status, row.receipt]


def _locks(subject: Subject) -> list[Any]:
    ids = {each.id for each in subject.deliverables}
    return [[row.id, row.text] for row in subject.records.locks if row.deliverable_id in ids]


def _standing(subject: Subject) -> list[Any] | None:
    row = subject.records.standing
    if row is None:
        return None
    # Not whether it is active: its last run, or a pause much later, takes nothing from a result.
    return [row.trigger, row.recipients, row.notify, row.ends_at, row.max_runs]


def _uses(subject: Subject) -> list[Any]:
    return [
        [item.letter, item.file.id, item.use, item.row.quotable, item.row.show_secrets]
        for item in subject.records.material
    ]


def _parts(subject: Subject) -> list[Any]:
    return [[*astuple(part)] for part in subject.records.parts]


def _promises(subject: Subject) -> list[Any]:
    return [
        [each.id, each.base_file_id, each.look_file_id, each.repairs, each.covers_file_ids]
        for each in subject.deliverables
    ]


def _reproductions(subject: Subject) -> list[Any]:
    return [
        [row.id, row.file_id, row.failed]
        for row in subject.records.reproductions
        if not subject.records.is_left_behind(row.created_at)
    ]


def _rules(subject: Subject) -> list[Any]:
    return [
        [item.letter, item.row.rules]
        for item in subject.records.material
        if item.use == MaterialUse.FOLLOW
    ]


def _choices(subject: Subject) -> list[Any]:
    """Not how much each thing counts: as long as the same comes first, the text still agrees."""
    found = []
    for row in subject.records.choices:
        choice, instead = as_contract(row), matter_of(row).instead
        names = [each.name for each in choice.options if not each.out]
        found.append(
            [row.claim_number, choice.winner, choice.close, sorted(names)]
            + ([instead.model_dump()] if instead else [])
            # They may have said that they do not want the comparison any more.
            + [said.id for said in subject.records.said_since(row.changed_at)]
        )
    return found


_READ = {
    Watch.FILE: lambda subject: _files(subject.records, subject.deliverables),
    Watch.EVERY_FILE: lambda subject: _files(subject.records, subject.records.deliverables),
    Watch.NAMES: lambda subject: [row.filename for row in subject.records.deliverables],
    Watch.CLAUSE: _clause,
    Watch.BRIEF: _brief,
    Watch.PURPOSE: _purpose,
    Watch.CLAIMS: _claim_basis,
    Watch.SUPPORT: _support,
    Watch.CONFLICTS: _conflicts,
    Watch.FACTS: _facts,
    Watch.SOURCES: _sources,
    Watch.SUPPLIED: lambda subject: [[row.id, row.sha256] for row in subject.records.files],
    Watch.OPENED: lambda subject: sorted(subject.records.opened),
    Watch.LIMITS: _limits,
    Watch.ACTIONS: _actions,
    Watch.LOCKS: _locks,
    Watch.STANDING: _standing,
    Watch.USES: _uses,
    Watch.PARTS: _parts,
    Watch.PROMISES: _promises,
    Watch.REPRODUCTIONS: _reproductions,
    Watch.CHOICES: _choices,
    Watch.RULES: _rules,
    Watch.HEADLINE: lambda subject: subject.records.headline,
    Watch.ABOVE: lambda subject: subject.records.told_above(subject.deliverables),
}
