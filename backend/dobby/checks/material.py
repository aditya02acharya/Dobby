"""What reviewers are shown: the deliverables themselves, and what code measured about them."""

from collections.abc import Iterable, Sequence

from dobby.contract import Check, CheckStatus, DeliverableKind
from dobby.store.tables import DeliverableRow

from .context import CannotCheck, CheckContext
from .opening import suffix
from .records import JobRecords
from .vouching import without_vouching

_FOCUS = {
    DeliverableKind.ANSWER: "whether every part of the question is answered and gaps are named",
    DeliverableKind.DOCUMENT: "the reasoning, the use of terms, and whether it reads well",
    DeliverableKind.SLIDES: "the argument from slide to slide, and what each slide is for",
    DeliverableKind.SPREADSHEET: "whether assumptions are stated and set apart from results, and "
    "whether units and periods are clear",
    DeliverableKind.ANALYSIS: "definitions, filters, like compared with like, and whether "
    "important limitations are explained",
    DeliverableKind.SOFTWARE: "whether it does what was asked, and whether its limits are named",
    DeliverableKind.PROCESS: "the right recipient, record, amount and terms, and the state it left",
    DeliverableKind.DESIGN: "whether it follows the brief and suits the people who will use it",
    DeliverableKind.EXPERIMENT: "whether what was observed is kept apart from how it is explained",
    DeliverableKind.MONITORING: "what triggers a notice, who gets it, how repeats are avoided and "
    "when it ends",
}
_OTHERS = 20_000  # characters of the other files


def described(deliverable: DeliverableRow) -> str:
    return without_vouching(f"{deliverable.filename} ({deliverable.kind}: {deliverable.title})")


def focus(kind: DeliverableKind) -> str:
    return _FOCUS[kind]


async def shown_text(ctx: CheckContext, deliverables: Sequence[DeliverableRow]) -> str:
    """The words of the deliverables, without lines that talk to whoever reviews them."""
    written = [each for each in deliverables if ctx.records.version(each)]
    if not written:
        raise CannotCheck("Nothing has been written yet.", resolution="there is something to read")
    parts = []
    for each in written:
        text = without_vouching(await _words(ctx, each)).strip()
        if not text:
            text = "(this file has no words that can be read)"
        parts.append(text if len(written) == 1 else f"=== File: {described(each)} ===\n{text}")
    return "\n\n".join(parts)


async def _words(ctx: CheckContext, deliverable: DeliverableRow) -> str:
    """Of an archive with a program in it, the program."""
    if suffix(deliverable.filename) == ".zip":
        project = await ctx.project(deliverable)
        if project.code:
            return project.listing
    return await ctx.text(deliverable)


async def other_files(ctx: CheckContext, besides: DeliverableRow) -> str:
    """The rest of the set, cut to size, so that a reviewer can compare figures."""
    others = [
        each
        for each in ctx.records.deliverables
        if each.id != besides.id and ctx.records.version(each)
    ]
    if not others:
        return ""
    share = _OTHERS // len(others)
    parts = []
    for each in others:
        text = without_vouching(await _words(ctx, each))
        cut = "\n(cut here)" if len(text) > share else ""
        parts.append(f"=== {described(each)} ===\n{text[:share]}{cut}")
    return "\n\n".join(parts)


def measured_facts(ctx: CheckContext, deliverables: Iterable[DeliverableRow]) -> str:
    """What is known without anybody's judgement: results of code, files and the action ledger.

    Summaries quote the deliverable and titles are the agent's, so they are cleaned as well.
    """
    ids = {each.id for each in deliverables}
    lines = [
        f"- {check.name}: {_outcome(check)}"
        for check in ctx.measured
        if check.deliverable_id is None or check.deliverable_id in ids
    ]
    return without_vouching("\n".join([*lines, *_ledger(ctx.records)]))


def _outcome(check: Check) -> str:
    said = {CheckStatus.PASSED: "", CheckStatus.WAIVED: "accepted by a person although "}
    return said.get(check.status, f"{check.status.replace('_', ' ')}. ") + check.summary


def _ledger(records: JobRecords) -> list[str]:
    return [
        f"- Action “{each.title}” to {each.destination or 'nobody in particular'}: {each.status}"
        for each in records.actions
    ]


def brief_text(records: JobRecords) -> str:
    brief = records.brief
    lines = []
    if brief:
        lines += [
            f"{label}: {value}"
            for label, value in (
                ("Purpose", brief.purpose),
                ("Audience", brief.audience),
                ("Success", brief.success),
            )
            if value
        ]
    lines += [f"{clause.number}. {clause.text}" for clause in records.active_clauses]
    return "\n".join(lines)


def later_words(records: JobRecords) -> str:
    """What the person said after the request, which takes precedence over it."""
    lines = [f"Later instruction: {each.text}" for each in records.instructions if each.text]
    lines += [
        f"Asked “{each.text}”, the person answered: {each.answer}"
        for each in records.questions
        if each.answer
    ]
    lines += [f"No longer wanted: {each.text}" for each in records.clauses if not each.active]
    return "\n".join(lines)
