"""What reviewers are shown: the deliverables themselves, and what code measured about them."""

import re
from collections.abc import Iterable, Sequence
from html import unescape

from dobby.contract import Check, CheckStatus, ClauseOrigin, DeliverableKind, Effect
from dobby.core.errors import DobbyError
from dobby.deliverables.content_block import own_code
from dobby.evidence.marks import without_markers
from dobby.jobs.guesses import open_guesses
from dobby.sources.said import answered, own_lines, picked
from dobby.store.tables import ClauseRow, CommandRow, DeliverableRow
from dobby.tools.pointed import pointed_at

from .context import CannotCheck, CheckContext
from .headings import ABOVE, NO_WORDS, of_file
from .nature import WITHOUT_WORDS, kinds_of
from .opening import suffix
from .records import JobRecords
from .vouching import without_vouching
from .words import count, unreported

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
    DeliverableKind.INTERACTIVE: "whether it suits the people it is for, what they learn or do "
    "with it, and whether its explanations are right",
}
_OTHERS = 20_000  # characters of the other files
_CHANGED = 12_000  # characters of the lines that differ from what the person gave
_SIGNS = {"added": "+", "removed": "-"}
_WRITING = re.compile(r"<(?:\w+:)?text\b[^>]*>(.*?)</(?:\w+:)?text>", re.DOTALL)
_TAG = re.compile(r"<[^>]*>")
_LINK = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")  # in Markdown; no reader sees the address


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
            text = NO_WORDS
        parts.append(text if len(written) == 1 else f"{of_file(described(each))}\n{text}")
    return "\n\n".join(parts)


def told_above(records: JobRecords, deliverables: Sequence[DeliverableRow]) -> str:
    said = without_vouching(records.told_above(deliverables)).strip()
    return f"{ABOVE}\n{said}" if said else ""


async def _words(ctx: CheckContext, deliverable: DeliverableRow) -> str:
    """Of an archive with a program in it, the program."""
    if suffix(deliverable.filename) == ".zip":
        project = await ctx.project(deliverable)
        if project.code:
            return project.listing
    if deliverable.kind == DeliverableKind.INTERACTIVE and suffix(deliverable.filename) != ".zip":
        # What it asks, explains and does stands in its scripts, and the words leave those out.
        return own_code((await ctx.data(deliverable)).decode("utf-8", "replace"))
    text = await ctx.text(deliverable)
    # The source of a drawing says nothing to a reader, and may be longer than any report.
    return _words_in_drawing(text) if suffix(deliverable.filename) == ".svg" else text


def _words_in_drawing(source: str) -> str:
    """One line for each piece of writing in an SVG file."""
    lines = (" ".join(_TAG.sub(" ", each[1]).split()) for each in _WRITING.finditer(source))
    return "\n".join(unescape(line) for line in lines if line)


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


async def measured_facts(ctx: CheckContext, deliverables: Sequence[DeliverableRow]) -> str:
    """What is known without anybody's judgement: results of code, files and the action ledger.

    Summaries quote the deliverable and titles are the agent's, so they are cleaned as well.
    """
    files = {each.id: each.filename for each in deliverables}
    # With several files, each line says which of them it is about.
    about = {id_: f" ({name})" if len(files) > 1 else "" for id_, name in files.items()}
    lines = [
        f"- {check.name}{about.get(check.deliverable_id or '', '')}: {_outcome(check)}"
        for check in ctx.measured
        if check.deliverable_id is None or check.deliverable_id in files
    ]
    lengths = [await _length(ctx, each) for each in deliverables if _is_prose(ctx, each)]
    changed = [await _changed_lines(ctx, each) for each in deliverables if each.base_file_id]
    never = [f"- {each}" for each in unreported(ctx.records)]
    return without_vouching("\n".join([*lines, *lengths, *_ledger(ctx.records), *never, *changed]))


async def _changed_lines(ctx: CheckContext, deliverable: DeliverableRow) -> str:
    """Of a changed copy, so that a reviewer sees what nobody asked for."""
    number = ctx.version_of(deliverable).number
    try:
        changes = await ctx.bench.changes.read(ctx.records.job.id, deliverable.id, number)
    except DobbyError:
        return ""  # the check that compares them says why
    parts = [f"- Lines that differ from {changes.against}, which the person gave:"]
    for file in changes.files:
        parts.append(f"  {file.path} ({file.status})")
        parts += [
            f"  {_SIGNS[line.kind]} {line.text}" for line in file.lines if line.kind != "same"
        ]
    text = "\n".join(parts)
    return text if len(text) <= _CHANGED else f"{text[:_CHANGED]}\n  (cut here)"


def _is_prose(ctx: CheckContext, deliverable: DeliverableRow) -> bool:
    kinds = kinds_of(deliverable.kind, deliverable.filename)
    written = ctx.records.version(deliverable) is not None
    return written and bool(kinds - WITHOUT_WORDS) and DeliverableKind.SPREADSHEET not in kinds


async def _length(ctx: CheckContext, deliverable: DeliverableRow) -> str:
    """People ask for "at most 500 words", and no model can count them."""
    text = _LINK.sub(r"\1", without_markers(await ctx.text(deliverable)))
    words = [each for each in text.split() if any(map(str.isalnum, each))]
    characters = sum(map(len, words))
    return (
        f"- Length of {deliverable.filename}: {count(len(words), 'word')}, "
        f"{characters} characters without spaces. Source notes are not counted."
    )


def _outcome(check: Check) -> str:
    said = {CheckStatus.PASSED: "", CheckStatus.WAIVED: "accepted by a person although "}
    return said.get(check.status, f"{check.status.replace('_', ' ')}. ") + check.summary


def _ledger(records: JobRecords) -> list[str]:
    return [
        f"- Action “{each.title}” to {each.destination or 'nobody in particular'}: {each.status}"
        for each in records.actions
    ]


def guesses_text(records: JobRecords) -> str:
    """What the work rests on and nobody has confirmed. Those that matter to the reader have to be
    said in the work itself."""
    guesses = open_guesses(
        records.clauses, records.questions, records.claims, records.evidence, records.material
    )
    return "\n".join(
        f"- {'(changes little) ' if each.changes == Effect.LITTLE else ''}{each.text} {each.why}"
        for each in guesses
    )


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
    lines += [f"{clause.number}. {_mark(clause)}{clause.text}" for clause in records.active_clauses]
    return "\n".join(lines)


def _mark(clause: ClauseRow) -> str:
    return "[assumed] " if clause.origin == ClauseOrigin.ASSUMED else ""


def later_words(records: JobRecords) -> str:
    """What the person said after the request, which takes precedence over it."""
    said = instruction_words(records, records.own_instructions)
    return "\n".join(filter(None, [said, agreed_words(records)]))


def instruction_words(records: JobRecords, said: Iterable[CommandRow]) -> str:
    lines = []
    for each in said:
        about = pointed_at(each, records.clauses)
        lines.append(f"Later instruction{f' ({about})' if about else ''}: {each.text}")
    return "\n".join(lines)


def agreed_words(records: JobRecords) -> str:
    """Answers, decisions about a result, lines of their own, and what they no longer want."""
    lines = [
        f"Asked “{each.text}”, the person answered: {each.answer}"
        for each in answered(records.questions)
    ]
    lines += [
        f"The person decided about the result of round {each.round}: {picked(each)}"
        for each in records.ask_answers
    ]
    lines += [
        f"{'Written' if each.origin == ClauseOrigin.WRITTEN else 'Confirmed'} by them, line "
        f"{each.number}: {each.text}"
        for each in own_lines(records.clauses)
    ]
    lines += [f"No longer wanted: {each.text}" for each in records.clauses if not each.active]
    return "\n".join(lines)
